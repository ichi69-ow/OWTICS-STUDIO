"""Local studio catalog; app databases are only opened read-only."""
import hashlib,json,os,sqlite3,tempfile,time,uuid
from contextlib import contextmanager,closing
from pathlib import Path
from fractions import Fraction
REPO=Path(__file__).resolve().parents[2]
DATA=Path(os.getenv('OWTICS_HUB_DATA',str(REPO/'local/studio')))
MEDIA={'.png','.jpg','.jpeg','.webp','.gif','.wav','.mp3','.ogg','.flac','.m4a','.mp4','.mkv','.mov','.svg'}
APPS=[('short-studio','쇼츠 편집실','세로 방송 쇼츠',8765),('dc-shorts-studio','숏츠생성기','커뮤니티 숏츠',8766),('ow-autocut','OW AutoCut','대회 영상',None),('midseason-editor','미드시즌 스튜디오','개인 영상',None),('obs-tracker','OBS 트래커 Lite','상태 기록',None),('premiere-panel','Premiere 패널','프리미어 검수·출력',None)]
def digest(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        while b:=f.read(1024*1024):h.update(b)
    return h.hexdigest()
def atomic(p,value):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if Path(tmp).exists():Path(tmp).unlink()
@contextmanager
def db():
    DATA.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DATA/'catalog.sqlite3');c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,hash TEXT UNIQUE,name TEXT,tags TEXT);
    CREATE TABLE IF NOT EXISTS locations(asset TEXT,path TEXT UNIQUE,PRIMARY KEY(asset,path));
    CREATE TABLE IF NOT EXISTS manifests(work TEXT,revision INTEGER,body TEXT,hash TEXT,confirmed INTEGER,PRIMARY KEY(work,revision));
    CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY,app TEXT,stage TEXT,note TEXT,at REAL);
    ''')
    try:
        with c:yield c
    finally:c.close()
def register(path,tags=''):
    p=Path(path).expanduser().resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in MEDIA:raise ValueError('영상·소리·이미지 파일만 등록할 수 있습니다.')
    if any(x.lower() in {'.git','.aws','.ssh','game-prototypes','recovered-worktrees'} for x in p.parts):raise ValueError('제작 자료 경로가 아닙니다.')
    h=digest(p);aid='asset_'+h[:24]
    with db() as c:
        c.execute('INSERT OR IGNORE INTO assets VALUES(?,?,?,?)',(aid,h,p.name,str(tags)[:2000]))
        # Replacing a file at the same path changes its identity, not the old asset.
        c.execute('INSERT INTO locations VALUES(?,?) ON CONFLICT(path) DO UPDATE SET asset=excluded.asset',(aid,str(p)))
    return aid
def assets(query=''):
    with db() as c:
        rows=c.execute('SELECT * FROM assets WHERE name LIKE ? OR tags LIKE ? ORDER BY name',('%'+query+'%','%'+query+'%')).fetchall()
        out=[]
        for r in rows:
            item=dict(r);item['paths']=[x[0] for x in c.execute('SELECT path FROM locations WHERE asset=?',(r['id'],))]
            item['available']=any(Path(p).is_file() for p in item['paths']);item.update(usage(r['id'],c));out.append(item)
        return out
def usage(aid,c):
    latest=c.execute('SELECT m.body FROM manifests m JOIN (SELECT work,MAX(revision) rev FROM manifests WHERE confirmed=1 GROUP BY work) t ON m.work=t.work AND m.revision=t.rev').fetchall()
    works=0;appearances=0
    for row in latest:
        active=[x for x in json.loads(row[0])['placements'] if x['asset_id']==aid and x.get('enabled',True)]
        if not active:continue
        works+=1;groups={}
        for x in active:groups.setdefault(x['group_id'],set()).add((x['in_frame'],x['out_frame'],x['source_in'],x['source_out']))
        for spans in groups.values():
            prev=None
            for span in sorted(spans):
                if prev is None or not(prev[1]==span[0] and prev[3]==span[2]):appearances+=1
                prev=span
    return dict(works=works,appearances=appearances)
def manifest(body,confirmed=False):
    if not isinstance(body,dict):raise ValueError('전달 내용은 JSON 객체여야 합니다.')
    if body.get('schema')!=1:raise ValueError('지원하지 않는 전달 형식입니다.')
    work=body.get('work_id');rev=body.get('revision');fps=body.get('fps')
    if not isinstance(work,str) or not work.strip() or type(rev)is not int or rev<1:raise ValueError('작품 ID와 양의 정수 버전이 필요합니다.')
    if not isinstance(fps,list) or len(fps)!=2 or any(type(x)is not int or x<=0 for x in fps):raise ValueError('fps는 양의 정수 [분자,분모]입니다.')
    Fraction(*fps)
    rows=body.get('placements')
    if not isinstance(rows,list) or len(rows)>10000:raise ValueError('잘못된 배치 목록입니다.')
    with db() as c:
        for r in rows:
            if not isinstance(r,dict):raise ValueError('각 배치는 JSON 객체여야 합니다.')
            if not c.execute('SELECT 1 FROM assets WHERE id=?',(r.get('asset_id'),)).fetchone():raise ValueError('등록되지 않은 소스입니다.')
            if not isinstance(r.get('group_id'),str) or not r['group_id']:raise ValueError('사용 구간의 그룹 ID가 필요합니다.')
            if 'enabled' in r and type(r['enabled'])is not bool:raise ValueError('enabled는 true 또는 false여야 합니다.')
            for a,b in [('in_frame','out_frame'),('source_in','source_out')]:
                if any(type(r.get(k))is not int for k in (a,b)) or r[a]<0 or r[b]<=r[a]:raise ValueError('프레임 범위는 [시작,끝) 양의 길이여야 합니다.')
        if confirmed:
            p=Path(body.get('output_path','')).resolve()
            if p.suffix.lower()!='.mp4' or not p.is_file() or digest(p)!=body.get('output_hash'):raise ValueError('확정할 MP4와 해시가 일치하지 않습니다.')
        raw=json.dumps(body,ensure_ascii=False,sort_keys=True);h=hashlib.sha256(raw.encode()).hexdigest()
        old=c.execute('SELECT hash FROM manifests WHERE work=? AND revision=?',(work,rev)).fetchone()
        if old and old[0]!=h:raise ValueError('같은 편집 버전의 내용이 달라졌습니다. 버전을 올리세요.')
        c.execute('INSERT INTO manifests VALUES(?,?,?,?,?) ON CONFLICT(work,revision) DO UPDATE SET confirmed=MAX(confirmed,excluded.confirmed)',(work,rev,raw,h,int(confirmed)))
    return {'work_id':work,'revision':rev,'confirmed':bool(confirmed),'note':'소스 사용 기록용 검수이며 유튜브 업로드 승인이 아닙니다.'}
def terms():
    p=DATA/'terms.json'
    return json.loads(p.read_text('utf-8')) if p.exists() else []
def save_terms(rows):
    if not isinstance(rows,list) or len(rows)>1000:raise ValueError('교정 목록 형식이 올바르지 않습니다.')
    seen=set()
    for r in rows:
        if not isinstance(r,dict):raise ValueError('각 교정은 JSON 객체여야 합니다.')
        a,b=r.get('before'),r.get('after')
        if not isinstance(a,str) or not isinstance(b,str) or not a.strip() or not b.strip() or max(len(a),len(b))>100 or a in seen:raise ValueError('중복 없는 짧은 이름 교정만 저장하세요.')
        if r.get('confirmed') is not True:raise ValueError('직접 확인한 교정만 공유합니다.')
        seen.add(a)
    atomic(DATA/'terms.json',rows)
def jobs():
    found=[];errors=[]
    roots=[REPO/'apps/short-studio/data',Path.home()/'Desktop/ShortStudio-Windows-Live/ShortStudio/data']
    seen=set()
    for root in roots:
        p=root/'studio.sqlite3'
        if not p.exists() or p.resolve() in seen:continue
        seen.add(p.resolve())
        try:
            with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
                c.row_factory=sqlite3.Row
                cols={r[1] for r in c.execute('PRAGMA table_info(clips)')}
                wanted=[k for k in ['id','title','state','rev','rendered','approved_rev','trashed'] if k in cols]
                for r in c.execute('SELECT '+','.join(wanted)+' FROM clips ORDER BY id DESC LIMIT 1000'):found.append({'app':'short-studio','data_root':str(root),**dict(r)})
        except sqlite3.Error:errors.append({'app':'short-studio','message':'작업 DB를 읽을 수 없습니다. 앱의 상태를 확인하세요.'})
    p=REPO/'apps/dc-shorts-studio/data/studio.sqlite3'
    # DC DB filename differs by version; discover only the known local data directory.
    for p in (REPO/'apps/dc-shorts-studio/data').glob('*.sqlite3'):
        try:
            with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
                c.row_factory=sqlite3.Row;cols={r[1] for r in c.execute('PRAGMA table_info(posts)')}
                wanted=[k for k in ['id','title','status','reviewed'] if k in cols]
                if wanted:
                    for r in c.execute('SELECT '+','.join(wanted)+' FROM posts ORDER BY id DESC LIMIT 1000'):found.append({'app':'dc-shorts-studio',**dict(r)})
        except sqlite3.Error:errors.append({'app':'dc-shorts-studio','message':'작업 DB 읽기 실패'})
    return {'items':found,'errors':errors,'limit_per_database':1000}
def state(query=''):
    with db() as c:evidence=[dict(r) for r in c.execute('SELECT * FROM evidence ORDER BY at DESC LIMIT 50')]
    return {'apps':[{'id':a,'name':b,'purpose':d,'path':str(REPO/'apps'/a),'url':f'http://127.0.0.1:{port}' if port else None,'design':'프로그램별 유지','source_exists':(REPO/'apps'/a).exists()}for a,b,d,port in APPS], 'assets':assets(query),'terms':terms(),'jobs':jobs(),'evidence':evidence}
