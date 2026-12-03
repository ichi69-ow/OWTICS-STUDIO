"""Live worker progress and durable stage changes. Updated by the serial worker."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
import time

from store import db, ROOT

_lock = threading.Lock()
_job = {}

def init_monitor():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS job_events(
                  id INTEGER PRIMARY KEY, at REAL, kind TEXT, item INTEGER, stage TEXT)""")
        c.execute("DELETE FROM status WHERE key IN ('chat','obs','engine','input')")

def record(kind, item, stage):
    with db() as c:
        c.execute("INSERT INTO job_events(at,kind,item,stage) VALUES(?,?,?,?)",
                  (time.time(), kind, item, stage))
        c.execute("DELETE FROM job_events WHERE id <= (SELECT max(id)-5000 FROM job_events)")

@contextmanager
def working(kind, item, stage):
    global _job
    with _lock:
        _job = {"kind":kind, "item":item, "started":time.time()}
    began=time.time();failed=False
    try:
        progress(stage)
        yield
    except BaseException:
        failed=True
        raise
    finally:
        try:
            from activity_log import record as audit_record
            audit_record("처리 실패"if failed else"처리 완료",item if kind=="클립"else None,{"kind":kind,"item":item,"duration_ms":round((time.time()-began)*1000)})
        except sqlite3.OperationalError:pass
        with _lock:
            _job = {}

def progress(stage, done=None, total=None, unit=""):
    with _lock:
        if not _job:
            return
        changed = stage != _job.get("stage")
        _job.update(stage=stage, done=done, total=total, unit=unit, updated=time.time())
        kind, item = _job["kind"], _job["item"]
    if changed:
        record(kind, item, stage)

def read_monitor(c):
    with _lock:
        job = _job.copy()
    obs = "OBS 상태 신호 대기 · 스크립트 로드 여부 확인"
    try:
        fields=(ROOT/"bridge"/"heartbeat.txt").read_text("ascii").split()
        stamp, code = fields
        age = time.time()-float(stamp)
        if 0 <= age < 20:
            obs={"idle":"OBS 연결 · 방송 대기","live":"송출 중 · 녹화 신호 없음",
                 "both":"송출 및 녹화 중","rec":"녹화 중","paused":"녹화 일시정지"}.get(code,obs)
        else:obs="OBS 상태 신호 끊김 · OBS 실행 여부 확인"
    except (OSError,ValueError):
        pass
    history=[dict(r) for r in c.execute("SELECT at,kind,item,stage FROM job_events ORDER BY id DESC LIMIT 80")]
    return {"job":job,"obs":obs,"history":history}

class AudioReader:
    def __init__(self, stream, duration):
        self.stream=stream
        self.duration=duration
        self.bytes_read=0
        self.last_update=0
    def read(self, size):
        chunk=self.stream.read(size)
        self.bytes_read+=len(chunk)
        now=time.monotonic()
        if now-self.last_update>=0.6 or not chunk:
            progress("마이크 웃음 분석", min(self.duration,self.bytes_read/32000), self.duration, "초")
            self.last_update=now
        return chunk

def clip_busy(cid):
    with _lock:return _job.get('kind')=='클립'and _job.get('item')==int(cid)
