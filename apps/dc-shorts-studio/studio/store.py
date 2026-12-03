import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
OUTPUT = ROOT / 'output'
SOURCE = ROOT / 'shorts_src'
LOCK = threading.RLock()
DEFAULT = {
    'youtube_account_dir':str(Path.home()/'Desktop/ShortStudio-Windows-Live/ShortStudio/data'),
    'bgm_dirs': [r'E:\edit\SOUND', str(Path.home() / 'Videos/4K Video Downloader+')],
    'voice_engine': 'typecast', 'voice_id': 'tc_6059dad0b83880769a50502f',
    'voice_model': 'ssfm-v30', 'use_tts': False, 'use_bgm': False,
    'image_seconds': 4, 'video_max_seconds': 20, 'comments': 2,
    'design': 'premiere2607', 'fps': 60, 'show_cta': False,
    'font_vertical_percent': 110, 'font_tracking': -10, 'comment_seconds': 6,
    'bgm_volume': 0.089, 'voice_volume': 1.98,
    'list_url': 'https://gall.dcinside.com/mgallery/board/lists/?id=overwatch2&exception_mode=recommend',
    'pages': '1', 'duration_minutes': 60,
}


def now():
    return datetime.now().isoformat(timespec='seconds')


def tempdir():
    path=DATA/'tmp'
    path.mkdir(parents=True,exist_ok=True)
    return path


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


@contextmanager
def db():
    DATA.mkdir(exist_ok=True)
    c = sqlite3.connect(DATA / 'studio.sqlite3', timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    try:
        with c:yield c
    finally:c.close()


def init():
    for p in [DATA, OUTPUT, SOURCE, ROOT / '.합격']:
        p.mkdir(exist_ok=True)
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS posts(
          id TEXT PRIMARY KEY,title TEXT NOT NULL,folder TEXT NOT NULL,
          status TEXT DEFAULT 'ready',output TEXT,sha1 TEXT,bgm TEXT,
          rating INTEGER,bgm_rating INTEGER,note TEXT DEFAULT '',error TEXT DEFAULT '',
          seconds REAL,created TEXT,updated TEXT);
        CREATE TABLE IF NOT EXISTS jobs(
          id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,payload TEXT,status TEXT,
          total INTEGER DEFAULT 0,done INTEGER DEFAULT 0,current TEXT DEFAULT '',
          error TEXT DEFAULT '',created TEXT,updated TEXT);
        CREATE TABLE IF NOT EXISTS library(
          path TEXT PRIMARY KEY,seconds REAL,uses INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT,time TEXT,message TEXT);
        ''')
        c.execute("UPDATE jobs SET status='interrupted',error='프로그램 종료로 중단됨. 이어하기를 누르세요.' WHERE status IN ('running','queued','preparing')")
        c.execute("UPDATE posts SET status='ready',error='지난 실행이 중단되어 다시 만들 수 있습니다.' WHERE status='rendering'")
    from . import batch
    batch.migrate()


def settings():
    p = DATA / 'settings.json'
    cfg={**DEFAULT, **(json.loads(p.read_text(encoding='utf-8')) if p.exists() else {})}
    cfg['use_bgm']=False
    return cfg


def save_settings(values):
    cfg = settings()
    for k in DEFAULT:
        if k in values:
            cfg[k] = values[k]
    for key, lo, hi in [('image_seconds', 1, 30), ('video_max_seconds', 1, 180),
                         ('comments', 0, 2), ('duration_minutes', 0, 1440),
                         ('bgm_volume', 0, 2), ('voice_volume', 0, 5),
                         ('font_vertical_percent',80,150),('font_tracking',-100,100),
                         ('comment_seconds',3,20)]:
        cfg[key] = max(lo, min(hi, float(cfg[key])))
    cfg['comments'] = int(cfg['comments'])
    cfg['use_bgm']=False
    if cfg['voice_engine'] not in ('typecast', 'elevenlabs'):
        raise ValueError('음성 서비스를 선택하세요.')
    if cfg['design'] not in ('premiere2607','classic'):
        raise ValueError('영상 디자인을 선택하세요.')
    cfg['fps'] = 60 if int(cfg['fps']) == 60 else 30
    cfg['bgm_dirs'] = [str(Path(p).expanduser()) for p in cfg['bgm_dirs'] if str(p).strip()]
    with LOCK:
        atomic_json(DATA / 'settings.json', cfg)
        if values.get('api_key', '').strip():
            secrets = load_secrets()
            secrets[cfg['voice_engine']] = values['api_key'].strip()
            atomic_json(DATA / 'secrets.json', secrets)
    return cfg


def load_secrets():
    p = DATA / 'secrets.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def api_key(cfg):
    name = cfg['voice_engine']
    return os.environ.get('TYPECAST_API_KEY' if name == 'typecast' else 'ELEVENLABS_API_KEY') or load_secrets().get(name, '')


def rows(query, args=()):
    with db() as c:
        return [dict(x) for x in c.execute(query, args)]


def execute(query, args=()):
    with db() as c:
        cur = c.execute(query, args)
        return cur.lastrowid


def log(message):
    execute('INSERT INTO logs(time,message) VALUES(?,?)', (now(), str(message)))


def add_post(folder):
    folder = Path(folder).resolve()
    meta_path = folder / 'post.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8-sig')) if meta_path.exists() else {}
    import hashlib
    source_no=str(meta.get('no') or meta.get('post_id') or '')
    from urllib.parse import urlparse,parse_qs
    gallery=parse_qs(urlparse(meta.get('url','')).query).get('id',[''])[0]
    known=rows('SELECT id FROM posts WHERE folder=? OR (gallery=? AND source_no=? AND gallery<>\'\' AND source_no<>\'\') LIMIT 1',
               (str(folder),gallery,source_no))
    pid=known[0]['id'] if known else (gallery+':'+source_no if gallery and source_no else source_no or hashlib.sha1(str(folder).encode()).hexdigest()[:14])
    title = str(meta.get('title') or folder.name)
    with db() as c:
        c.execute('''INSERT INTO posts(id,title,folder,created,updated,gallery,source_no,source_title) VALUES(?,?,?,?,?,?,?,?)
          ON CONFLICT(id) DO UPDATE SET folder=excluded.folder,updated=excluded.updated,gallery=excluded.gallery,source_no=excluded.source_no''',
                  (pid,title,str(folder),now(),now(),gallery,source_no,title))
    return pid


def import_sources(path):
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError('원본 폴더를 찾을 수 없습니다.')
    folders = {p.parent for p in root.rglob('post.json')}
    if not folders:
        # Plain image/video folders are accepted as well.
        ext = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.mp4', '.webm', '.mkv'}
        for p in root.rglob('*'):
            if p.is_file() and p.suffix.lower() in ext and p.parent.name != 'media':
                folders.add(p.parent)
    for folder in sorted(folders):
        add_post(folder)
    log(f'원본 {len(folders)}개를 불러왔습니다.')
    return len(folders)
