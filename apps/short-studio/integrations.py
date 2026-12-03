import datetime as dt
import re
import time
from urllib.parse import urlsplit
from monitor import progress
from store import DATA, ROOT, clip_file, config, db, status

WATCH_JS = """selector => {
  if (window.__shortWatch === selector) return;
  document.querySelector(selector);
  let seen = new WeakSet(document.querySelectorAll(selector));
  let count = 0;
  const inspect = node => {
    if (node.nodeType !== 1) return;
    const found = node.matches(selector) ? [node] : node.querySelectorAll(selector);
    for (const row of found) if (!seen.has(row)) { seen.add(row); count++; }
  };
  const watcher = new MutationObserver(list => {
    for (const m of list) for (const node of m.addedNodes) inspect(node);
  });
  watcher.observe(document.documentElement,{childList:true,subtree:true});
  window.__shortWatch=selector;
  window.__shortRead=()=>{let n=count;count=0;return n;};
}"""

def chat_worker():
    while True:
        try:
            cfg=config(); url=cfg["weflab_url"]; sel=cfg["chat_selector"]
            if url.startswith("demo://"):
                status("chat","가상 위플랩 · 샘플 채팅 사용");time.sleep(5);continue
            parsed=urlsplit(url)
            if parsed.scheme!="https" or parsed.hostname not in ("weflab.com","www.weflab.com") or not parsed.path.startswith("/page/"):
                raise ValueError("위플랩에서 복사한 https://weflab.com/page/… 주소를 설정해줘.")
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser=pw.chromium.launch()
                page=browser.new_page()
                page.goto(url,wait_until="domcontentloaded",timeout=45000)
                total=0
                status("chat","위젯 열림 · 새 채팅 대기")
                while cfg["weflab_url"]==config()["weflab_url"] and sel==config()["chat_selector"]:
                    count=0
                    for frame in page.frames:
                        if not frame.evaluate("Boolean(document.documentElement)"):continue
                        frame.evaluate(WATCH_JS,sel)
                        count+=frame.evaluate("window.__shortRead()")
                    if count:
                        with db() as c:
                            c.execute("""INSERT INTO chat(sec,n) VALUES(?,?) ON CONFLICT(sec)
                                       DO UPDATE SET n=n+excluded.n""",(int(time.time()),count))
                        total+=count;status("chat",f"위플랩 수신 · {total}건")
                    time.sleep(.6)
        except Exception as e:
            # Browser errors can contain private widget URLs.
            status("chat",str(e) if isinstance(e,ValueError) else "위플랩 연결 대기 · URL, 테마 선택자, CONNECT 설치를 확인해줘.")
            time.sleep(8)

KST=dt.timezone(dt.timedelta(hours=9))

def next_slot(c,hhmm):
    hour,minute=map(int,hhmm.split(":")); now=dt.datetime.now(KST)
    slot=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
    if slot<=now+dt.timedelta(minutes=5):slot+=dt.timedelta(days=1)
    latest=c.execute("SELECT MAX(slot) FROM clips WHERE slot<>''").fetchone()[0]
    if latest:
        used=dt.datetime.fromisoformat(latest).astimezone(KST)
        if slot.date()<=used.date():slot=slot.replace(year=used.year,month=used.month,day=used.day)+dt.timedelta(days=1)
    return slot.astimezone(dt.timezone.utc).isoformat()

def authorize():
    from google_auth_oauthlib.flow import InstalledAppFlow
    f=DATA/"client_secret.json"
    if not f.exists():raise ValueError(f"Google 데스크톱 OAuth JSON을 {f}에 넣어줘.")
    flow=InstalledAppFlow.from_client_secrets_file(str(f),["https://www.googleapis.com/auth/youtube.upload"])
    cred=flow.run_local_server(port=0,access_type="offline",prompt="consent")
    save_token(cred)

def save_token(cred):
    tmp=DATA/"token.tmp";tmp.write_text(cred.to_json(),"utf-8")
    tmp.chmod(0o600);tmp.replace(DATA/"token.json")

class UncertainUpload(Exception):pass
class UploadDenied(Exception):pass
class UploadLimited(UploadDenied):pass

def upload(clip,mode):
    from premiere_bridge import verify_upload
    try:verify_upload(clip)
    except ValueError as exc:raise UploadDenied(str(exc)) from None
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import AuthorizedSession, Request
    from google.auth.exceptions import RefreshError
    token=DATA/"token.json"
    if not token.exists():raise UploadDenied("유튜브 계정 연결이 필요해.")
    creds=Credentials.from_authorized_user_file(str(token))
    if not creds.valid:
        try:creds.refresh(Request())
        except RefreshError:raise UploadDenied("유튜브 계정을 다시 연결해줘.") from None
        save_token(creds)
    path=clip_file(clip["id"],clip["rev"]);size=path.stat().st_size
    def check(r):
        if 400<=r.status_code<500 and r.status_code not in (408,429):
            try:
                details=r.json()["error"]["errors"]
                reason=str(details[0]["reason"])
                reason=reason if re.fullmatch(r"[a-zA-Z0-9_]+",reason) else ""
            except (ValueError,TypeError,KeyError,IndexError):
                reason=""
            if reason=='uploadLimitExceeded':raise UploadLimited('YouTube 업로드 한도 · 24시간 전송 대기, 로컬 편집은 가능')
            raise UploadDenied(f"유튜브 설정 확인 필요 (HTTP {r.status_code} {reason})")
        r.raise_for_status()
    with AuthorizedSession(creds) as http:
        url=clip["session"]
        if not url:
            video_status={"privacyStatus":"private"}
            if mode=="scheduled":video_status["publishAt"]=clip["slot"]
            r=http.post("https://www.googleapis.com/upload/youtube/v3/videos",
                params={"uploadType":"resumable","part":"snippet,status","notifySubscribers":"false"},
                headers={"X-Upload-Content-Type":"video/mp4","X-Upload-Content-Length":str(size)},
                json={"snippet":{"title":clip["title"],"description":clip["title"]+"\n#Shorts","categoryId":"20"},
                      "status":video_status},timeout=30)
            check(r);url=r.headers["Location"]
            with db() as c:c.execute("UPDATE clips SET session=? WHERE id=?",(url,clip["id"]))
        r=http.put(url,data=b"",headers={"Content-Length":"0","Content-Range":f"bytes */{size}"},allow_redirects=False,timeout=30)
        if r.status_code in (404,410):raise UncertainUpload("업로드 세션 만료 · 중복 방지를 위해 YouTube Studio에서 결과 확인")
        with path.open("rb") as f:
            while r.status_code==308:
                last=r.headers.get("Range","")
                match=re.fullmatch(r"bytes=0-(\d+)",last)
                if last and not match:raise UncertainUpload("업로드 범위를 확인해줘.")
                pos=int(match[1])+1 if match else 0
                progress("유튜브 업로드",pos,size,"바이트")
                f.seek(pos); chunk=f.read(8*1024*1024)
                if not chunk:raise UncertainUpload("유튜브 처리 결과를 확인해줘.")
                r=http.put(url,data=chunk,headers={"Content-Range":f"bytes {pos}-{pos+len(chunk)-1}/{size}","Content-Type":"video/mp4"},
                           allow_redirects=False,timeout=120)
            check(r)
            video=r.json().get("id")
            if not video:raise UncertainUpload("업로드 응답에 영상 ID가 없어.")
            return video

def bridge_tick():
    for f in sorted((ROOT/"bridge").glob("*.ready")):
        try:
            rows=f.read_text("utf-8-sig").splitlines()
            parts=[tuple(map(int,r.split())) for r in rows[1:]]
            from store import add_source
            add_source(rows[0],meta={"intervals":parts})
            f.rename(f.with_suffix(".done"));status("obs","방송 녹화 수신 · 분석 대기")
        except (OSError,ValueError) as exc:status("obs",f"녹화 인계 대기 · {exc}")
