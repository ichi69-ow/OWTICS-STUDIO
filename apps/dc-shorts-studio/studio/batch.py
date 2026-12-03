"""Persistent bulk selection, per-page checkpoints and per-item production status."""
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs,urlparse
from . import store as S


def migrate():
    with S.db() as db:
        for table, additions in {
            'posts':{'kept':'INTEGER DEFAULT 0','topic':"TEXT DEFAULT ''",'source_title':"TEXT DEFAULT ''",'edit_prompt':"TEXT DEFAULT ''",'edit_notes':"TEXT DEFAULT ''",'edit_overrides':"TEXT DEFAULT '{}'",'reviewed':'INTEGER DEFAULT 0','selected':'INTEGER DEFAULT 0','gallery':"TEXT DEFAULT ''",'source_no':"TEXT DEFAULT ''"},
            'jobs':{'stage':"TEXT DEFAULT ''",'request_key':'TEXT'}
        }.items():
            columns={r['name'] for r in db.execute('PRAGMA table_info('+table+')')}
            for name,kind in additions.items():
                if name not in columns:db.execute(f'ALTER TABLE {table} ADD COLUMN {name} {kind}')
        db.executescript('''
        CREATE TABLE IF NOT EXISTS trash_entries(post_id TEXT PRIMARY KEY,original_path TEXT,trash_path TEXT,previous_status TEXT,previous_reviewed INTEGER,deleted_at TEXT);
        CREATE TABLE IF NOT EXISTS youtube_uploads(post_id TEXT,sha1 TEXT,status TEXT,privacy TEXT,session TEXT DEFAULT '',video_id TEXT DEFAULT '',updated TEXT,PRIMARY KEY(post_id,sha1));
        CREATE TABLE IF NOT EXISTS post_tags(post_id TEXT,tag TEXT,PRIMARY KEY(post_id,tag));
        CREATE INDEX IF NOT EXISTS tag_lookup ON post_tags(tag,post_id);
        CREATE TABLE IF NOT EXISTS edit_history(id INTEGER PRIMARY KEY,post_id TEXT,prompt TEXT,notes TEXT,overrides TEXT,created TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS job_request_key ON jobs(request_key) WHERE request_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS post_source ON posts(gallery,source_no);
        CREATE TABLE IF NOT EXISTS candidates(
          key TEXT PRIMARY KEY,gallery TEXT,no TEXT,title TEXT,type TEXT,rec INTEGER DEFAULT 0,
          url TEXT,list_url TEXT,selected INTEGER DEFAULT 0,post_id TEXT,
          capture_status TEXT DEFAULT 'pending',error TEXT DEFAULT '',updated TEXT);
        CREATE TABLE IF NOT EXISTS list_members(
          job_id INTEGER,key TEXT,page INTEGER,PRIMARY KEY(job_id,key));
        CREATE INDEX IF NOT EXISTS list_members_page ON list_members(job_id,page);
        CREATE TABLE IF NOT EXISTS job_items(
          job_id INTEGER,stage TEXT,key TEXT,title TEXT,page INTEGER,status TEXT DEFAULT 'pending',
          error TEXT DEFAULT '',post_id TEXT,updated TEXT,PRIMARY KEY(job_id,stage,key));
        CREATE INDEX IF NOT EXISTS job_items_status ON job_items(job_id,stage,status);
        ''')
        for row in db.execute("SELECT id,folder FROM posts WHERE gallery='' AND source_no=''").fetchall():
            try:
                meta=json.loads((Path(row['folder'])/'post.json').read_text(encoding='utf-8-sig'))
                gallery=parse_qs(urlparse(meta.get('url','')).query).get('id',[''])[0]
                db.execute('UPDATE posts SET gallery=?,source_no=? WHERE id=?',(gallery,str(meta.get('no','')),row['id']))
            except (OSError,ValueError):pass
        db.execute("UPDATE posts SET source_title=title WHERE source_title=''")
        db.execute("UPDATE job_items SET status='pending' WHERE status='active'")


def seed(jid,stage,items):
    with S.db() as db:
        db.executemany('INSERT OR IGNORE INTO job_items(job_id,stage,key,title,page,updated) VALUES(?,?,?,?,?,?)',
          [(jid,stage,str(i['key']),i.get('title',''),i.get('page'),S.now()) for i in items])


def item(jid,stage,key,status,error='',post_id=None):
    S.execute('UPDATE job_items SET status=?,error=?,post_id=COALESCE(?,post_id),updated=? WHERE job_id=? AND stage=? AND key=?',
              (status,str(error),post_id,S.now(),jid,stage,str(key)))


def save_page(jid,page,posts):
    with S.db() as db:
        for p in posts:
            gallery=parse_qs(urlparse(p['list_url']).query).get('id',[''])[0]
            key=gallery+':'+str(p['no'])
            known=db.execute('SELECT id FROM posts WHERE gallery=? AND source_no=? LIMIT 1',(gallery,str(p['no']))).fetchone()
            db.execute('''INSERT INTO candidates(key,gallery,no,title,type,rec,url,list_url,post_id,capture_status,updated)
              VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET title=excluded.title,
              type=excluded.type,rec=excluded.rec,url=excluded.url,list_url=excluded.list_url,updated=excluded.updated''',
              (key,gallery,str(p['no']),p['title'],p.get('type',''),int(str(p.get('rec',0)).replace(',','') or 0),p['url'],p['list_url'],
               known['id'] if known else None,'done' if known else 'pending',S.now()))
            db.execute('INSERT INTO list_members(job_id,key,page) VALUES(?,?,?) ON CONFLICT(job_id,key) DO UPDATE SET page=MIN(page,excluded.page)',(jid,key,int(page)))


def latest_list():
    rows=S.rows("SELECT id FROM jobs WHERE kind='list' ORDER BY id DESC LIMIT 1")
    return rows[0]['id'] if rows else 0


def filters(target,query):
    args=[];where=[]
    if target=='candidates':
        jid=int(query.get('job_id') or latest_list())
        where.append('EXISTS(SELECT 1 FROM list_members lm WHERE lm.key=c.key AND lm.job_id=?)');args.append(jid)
        field='c.title';selected='c.selected'
        search=str(query.get('search','')).strip()
        status=query.get('status','all')
        if status=='pending':where.append("c.capture_status<>'done'")
        elif status=='captured':where.append("c.capture_status='done'")
        elif status=='done':where.append("p.status='done'")
        elif status=='failed':where.append("(c.capture_status='failed' OR p.status='failed')")
        if query.get('min_rec'):
            where.append('c.rec>=?');args.append(max(0,int(query['min_rec'])))
        if query.get('page_from'):
            where.append('EXISTS(SELECT 1 FROM list_members lp WHERE lp.key=c.key AND lp.job_id=? AND lp.page>=?)');args.extend([jid,int(query['page_from'])])
        if query.get('page_to'):
            where.append('EXISTS(SELECT 1 FROM list_members lp WHERE lp.key=c.key AND lp.job_id=? AND lp.page<=?)');args.extend([jid,int(query['page_to'])])
    else:
        field='p.title';selected='p.selected';search=str(query.get('search','')).strip()
        if query.get('status')!='deleted':where.append("p.status<>'deleted'")
        if str(query.get('kept',''))in('1','true'):where.append('p.kept=1')
        if query.get('topic'):where.append('p.topic=?');args.append(str(query['topic']))
        for tag in str(query.get('tags','')).split(','):
            if tag.strip():where.append('EXISTS(SELECT 1 FROM post_tags pt WHERE pt.post_id=p.id AND pt.tag=?)');args.append(tag.strip())
        if query.get('status')=='review_ready':where.append("p.reviewed=0 AND p.status='done'")
        elif query.get('status')=='kept':where.append('p.kept=1')
        elif query.get('status')=='unreviewed':where.append('p.reviewed=0')
        elif query.get('status')=='reviewed':where.append('p.reviewed=1')
        elif query.get('status')=='unfinished':where.append("p.status IN ('ready','failed')")
        elif query.get('status','all')!='all':where.append('p.status=?');args.append(query['status'])
    if search:
        where.append(field+' LIKE ?');args.append('%'+search+'%')
    if str(query.get('selected','')) in ('1','true'):where.append(selected+'=1')
    return (' AND '.join(where) or '1=1'),args


def listing(target,query):
    where,args=filters(target,query)
    limit=max(1,min(200,int(query.get('limit',100))));offset=max(0,int(query.get('offset',0)))
    if target=='candidates':
        base='FROM candidates c LEFT JOIN posts p ON p.id=c.post_id'
        fields='c.*,p.status AS render_status,(SELECT page FROM list_members lm WHERE lm.job_id=? AND lm.key=c.key) AS page'
        rows=S.rows('SELECT '+fields+' '+base+' WHERE '+where+' ORDER BY page,CAST(c.no AS INTEGER) DESC LIMIT ? OFFSET ?',
                    [int(query.get('job_id') or latest_list()),*args,limit,offset])
        selected='c.selected'
    else:
        base='FROM posts p';fields='p.*';selected='p.selected'
        rows=S.rows('SELECT '+fields+' '+base+' WHERE '+where+' ORDER BY CASE WHEN length(p.source_no)>0 THEN CAST(p.source_no AS INTEGER) ELSE 9223372036854775807 END ASC,p.created ASC,p.id ASC LIMIT ? OFFSET ?',[*args,limit,offset])
    counts=S.rows(f'SELECT COUNT(*) total,COALESCE(SUM({selected}),0) selected '+base+' WHERE '+where,args)[0]
    if target=='candidates':
        all_where,all_args=filters(target,{'job_id':query.get('job_id')})
        overall=S.rows('SELECT COUNT(*) total,COALESCE(SUM(c.selected),0) selected '+base+' WHERE '+all_where,all_args)[0]
    else:overall=S.rows('SELECT COUNT(*) total,COALESCE(SUM(selected),0) selected FROM posts')[0]
    if target=='posts':
        from .historic import rewrite
        for row in rows:
            row['render_title']=rewrite(row['title']);row['tags']=[x['tag']for x in S.rows('SELECT tag FROM post_tags WHERE post_id=? ORDER BY tag',(row['id'],))]
    return {'items':rows,'total':counts['total'],'matching_selected':counts['selected'],
            'selected_total':overall['selected'],'scope_total':overall['total'],'limit':limit,'offset':offset}


def selection(data):
    target=data.get('target','candidates');mode=data.get('mode','set')
    if target not in ('candidates','posts'):raise ValueError('선택할 목록을 확인하세요.')
    table='candidates' if target=='candidates' else 'posts';key='key' if target=='candidates' else 'id'
    if mode=='set':
        keys=list(dict.fromkeys(map(str,data.get('keys',[]))))
        if len(keys)>2000:raise ValueError('현재 화면 선택은 2,000개까지입니다. 전체 선택 버튼을 사용하세요.')
        with S.db() as db:
            db.executemany(f'UPDATE {table} SET selected=? WHERE {key}=?',[(int(bool(data.get('value'))),k) for k in keys])
    else:
        if mode not in ('all','none','invert'):raise ValueError('선택 동작을 확인하세요.')
        where,args=filters(target,data.get('query',{}))
        base='FROM candidates c LEFT JOIN posts p ON p.id=c.post_id' if target=='candidates' else 'FROM posts p'
        field='c.key' if target=='candidates' else 'p.id'
        expression='1-selected' if mode=='invert' else '1' if mode=='all' else '0'
        S.execute(f'UPDATE {table} SET selected={expression} WHERE {key} IN (SELECT {field} {base} WHERE {where})',args)
    return listing(target,{**data.get('query',{}),'limit':1})


def snapshot_selection(jid,kind,payload):
    """INSERT SELECT keeps huge selections out of HTTP bodies and Python lists."""
    if kind=='capture':
        where,args=filters('candidates',payload.get('query',{}));where+=' AND c.selected=1'
        with S.db() as db:
            db.execute('''INSERT OR IGNORE INTO job_items(job_id,stage,key,title,page,updated)
              SELECT ?,'capture',c.key,c.title,(SELECT page FROM list_members lm WHERE lm.job_id=? AND lm.key=c.key),?
              FROM candidates c LEFT JOIN posts p ON p.id=c.post_id WHERE '''+where,
              [jid,int(payload.get('query',{}).get('job_id') or latest_list()),S.now(),*args])
    elif kind=='render':
        if payload.get('ids'):
            seed(jid,'render',[{'key':x} for x in dict.fromkeys(payload['ids'])])
        else:
            where,args=filters('posts',payload.get('query',{}));where+=' AND p.selected=1'
            with S.db() as db:
                db.execute("INSERT OR IGNORE INTO job_items(job_id,stage,key,title,post_id,updated) SELECT ?,'render',p.id,p.title,p.id,? FROM posts p WHERE "+where,[jid,S.now(),*args])
    return S.rows('SELECT COUNT(*) n FROM job_items WHERE job_id=?',(jid,))[0]['n']


def stages(jid):
    result={}
    for row in S.rows('SELECT stage,status,COUNT(*) n FROM job_items WHERE job_id=? GROUP BY stage,status',(jid,)):
        result.setdefault(row['stage'],{'total':0,'done':0,'failed':0,'pending':0,'active':0,'skipped':0})
        result[row['stage']]['total']+=row['n'];result[row['stage']][row['status']]=row['n']
    return result


def job_view(row):
    row=dict(row)
    payload=json.loads(row.pop('payload','{}'))
    if row['kind']=='list':
        if not payload:
            payload=json.loads(S.rows('SELECT payload FROM jobs WHERE id=?',(row['id'],))[0]['payload'])
        row['pages']=payload.get('pages','');row['gallery']=parse_qs(urlparse(payload.get('url','')).query).get('id',[''])[0]
    row['stages']=stages(row['id'])
    if row['kind']=='list':
        row['discovered']=S.rows('SELECT COUNT(*) n FROM list_members WHERE job_id=?',(row['id'],))[0]['n']
    count=S.rows('SELECT MAX(page) page FROM job_items WHERE job_id=? AND stage=\'list\' AND status IN (\'done\',\'skipped\')',(row['id'],))[0]
    row['last_page']=count['page']
    try:row['elapsed_seconds']=max(0,int(((datetime.now() if row['status'] in ('running','queued') else datetime.fromisoformat(row['updated']))-datetime.fromisoformat(row['created'])).total_seconds()))
    except (ValueError,TypeError):row['elapsed_seconds']=0
    return row


def dashboard():
    post_counts={r['status']:r['n'] for r in S.rows('SELECT status,COUNT(*) n FROM posts GROUP BY status')}
    return {'posts_total':sum(post_counts.values()),'posts':post_counts,
            'candidates':S.rows('SELECT COUNT(*) n FROM candidates')[0]['n'],
            'selected_candidates':S.rows('SELECT COUNT(*) n FROM candidates WHERE selected=1')[0]['n'],
            'queued':S.rows("SELECT COUNT(*) n FROM jobs WHERE status='queued'")[0]['n'],
            'latest_list':latest_list()}


def neighbor(pid,query,direction):
    records=S.rows('SELECT * FROM posts WHERE id=?',(pid,))
    if not records:raise ValueError('현재 영상을 찾을 수 없습니다.')
    current=records[0];where,args=filters('posts',query)
    rank="CASE WHEN length(p.source_no)>0 THEN CAST(p.source_no AS INTEGER) ELSE 9223372036854775807 END"
    try:number=int(current['source_no'])if current['source_no']else 9223372036854775807
    except ValueError:number=0
    op='>'if direction>=0 else'<'
    order='ASC'if direction>=0 else'DESC'
    rows=S.rows(f"SELECT p.id FROM posts p WHERE {where} AND ({rank},COALESCE(p.created,''),p.id) {op} (?,?,?) ORDER BY {rank} {order},COALESCE(p.created,'') {order},p.id {order} LIMIT 1",[*args,number,current['created']or'',pid])
    return {'id':rows[0]['id']if rows else None}
