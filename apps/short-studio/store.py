import contextlib
import json
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("SHORTSTUDIO_DATA", ROOT / "data")).resolve()
ASSETS = ROOT / "assets"
CONFIG = ROOT / "settings.local.json"
DEFAULTS = {
    "weflab_url": "demo://weflab/chat",
    "chat_selector": ".chat_list .chat_box.chat",
    "mic_track": 2, "mix_track": 1, "audio_detector": "rhythm",
    "auto_captions": False, "publish_mode": "local", "schedule_kst": "18:00",
    "upload_daily_max":5,"upload_interval_minutes":30,"edit_minutes": 15, "pre_seconds": 12, "post_seconds": 5,
    "chat_delay": 3, "min_chat_per_5s": 6, "auto_premiere_markers": True, "laugh_threshold": 0.18
}

def config():
    settings = DEFAULTS.copy()
    if CONFIG.exists():
        settings.update(json.loads(CONFIG.read_text("utf-8-sig")))
    return settings

def init():
    for p in (DATA, DATA/"clips", ROOT/"bridge", ROOT/"inbox"):
        p.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sources (
          id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, path TEXT, demo INTEGER,
          meta TEXT, state TEXT DEFAULT 'waiting', duration REAL DEFAULT 0, note TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS clips (
          id INTEGER PRIMARY KEY, source INTEGER, start REAL, end REAL, title TEXT,
          reason TEXT, rev INTEGER DEFAULT 1, rendered INTEGER DEFAULT 0,
          state TEXT DEFAULT 'render', note TEXT DEFAULT '', hold INTEGER DEFAULT 0,
          ready_at REAL DEFAULT 0, slot TEXT DEFAULT '', session TEXT DEFAULT '',
          youtube TEXT DEFAULT '', attempts INTEGER DEFAULT 0, retry_at REAL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS edits (id INTEGER PRIMARY KEY, clip INTEGER, start REAL, end REAL, title TEXT);
        CREATE TABLE IF NOT EXISTS chat (sec INTEGER PRIMARY KEY, n INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS status (key TEXT PRIMARY KEY, val TEXT);
        """)
        if 'edit_priority' not in {r['name']for r in c.execute('PRAGMA table_info(clips)')}:
            c.execute('ALTER TABLE clips ADD COLUMN edit_priority REAL DEFAULT 0')
        for name,kind in {'approved_rev':'INTEGER DEFAULT 0','trashed':'INTEGER DEFAULT 0','edit_data':"TEXT DEFAULT '{}'"}.items():
            if name not in {r['name']for r in c.execute('PRAGMA table_info(clips)')}:
                c.execute(f'ALTER TABLE clips ADD COLUMN {name} {kind}')
        if 'trashed'not in{r['name']for r in c.execute('PRAGMA table_info(sources)')}:
            c.execute('ALTER TABLE sources ADD COLUMN trashed INTEGER DEFAULT 0')
        c.executescript('CREATE TABLE IF NOT EXISTS trash_files(clip INTEGER,path TEXT,stored TEXT); CREATE TABLE IF NOT EXISTS delivery_log(clip INTEGER,video TEXT PRIMARY KEY,at REAL);')
        c.execute("CREATE TABLE IF NOT EXISTS clip_flags(clip INTEGER PRIMARY KEY,kept INTEGER NOT NULL DEFAULT 0)")
        c.execute("UPDATE sources SET state='waiting' WHERE state='processing'")
        c.execute("UPDATE clips SET state='queue' WHERE state='uploading'")

@contextlib.contextmanager
def db():
    c = sqlite3.connect(DATA/"studio.sqlite3", timeout=20)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()

def status(key, val):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO status VALUES (?,?)", (key, str(val)))

def add_source(path, demo=False, meta=None):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in (".mp4",".mkv",".mov",".m4v"):
        raise ValueError("MP4 또는 MKV 녹화 파일을 선택해줘.")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        stat = path.stat()
        fingerprint = f"{path}|{stat.st_size}|{stat.st_mtime_ns}"
        c.execute("INSERT OR IGNORE INTO sources(fingerprint,path,demo,meta) VALUES (?,?,?,?)",
                  (fingerprint,str(path),int(demo),json.dumps(meta or {})))
        return c.execute("SELECT id FROM sources WHERE fingerprint=?",(fingerprint,)).fetchone()[0]

def clip_file(clip_id, rev):
    return DATA/"clips"/f"{int(clip_id)}-v{int(rev)}.mp4"

def get_clip(c, clip_id):
    row = c.execute("""SELECT c.*, s.path, s.duration, s.demo, s.meta FROM clips c
                       JOIN sources s ON s.id=c.source WHERE c.id=?""", (clip_id,)).fetchone()
    if not row:
        raise ValueError("클립을 찾을 수 없어.")
    return dict(row)

def snapshot():
    with db() as c:
        clips=[dict(x) for x in c.execute("""SELECT c.id,source,start,end,title,reason,rev,rendered,c.state,
          c.note,c.edit_data AS _edit,hold,ready_at,slot,youtube,demo,attempts,retry_at,approved_rev,c.trashed,(session<>'') AS has_session FROM clips c JOIN sources s ON s.id=c.source
          ORDER BY source DESC,start""")]
        sources=[dict(x) for x in c.execute("SELECT id,path,demo,state,note,trashed FROM sources ORDER BY id DESC")]
        flags=dict(c.execute('SELECT clip,kept FROM clip_flags'))
        for clip in clips:clip['kept']=bool(flags.get(clip['id'],0))
        paths={r['id']:Path(r['path']).is_file()for r in c.execute('SELECT id,path FROM sources')}
        for clip in clips:
            caption_data=json.loads(clip.pop('_edit')or'{}');clip['caption_pending']=bool(caption_data.get('pending_captions'));clip['caption_token']=caption_data.get('caption_token',0)
            clip['premiere_master']=bool(caption_data.get('premiere_master'))
            clip['source_missing']=not paths.get(clip['source'],False)
            clip['can_edit']=not clip['trashed'] and not clip['source_missing'] and not clip['has_session'] and clip['state'] not in ('sent','uploading','uncertain')
            clip['has_mp4']=bool(clip['rendered'] and clip_file(clip['id'],clip['rendered']).is_file())
        for s in sources:
            s["path"]=Path(s["path"]).name
        from monitor import read_monitor
        from review_flow import policy
        return {"version":"0.13.0","upload_policy":policy(),"monitor":read_monitor(c),"has_token":(DATA/"token.json").is_file(),"clips":clips,"sources":sources,"status":dict(c.execute("SELECT key,val FROM status")),
                "export_folder":str(DATA/"exports"),"mode":config()["publish_mode"],"now":time.time()}
