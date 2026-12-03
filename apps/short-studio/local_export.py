"""MP4 export stays independent of YouTube delivery."""
import os,re,shutil,time
from pathlib import Path
from store import DATA,db,get_clip,clip_file

def export(ids=None):
    folder=DATA/'exports';folder.mkdir(parents=True,exist_ok=True)
    with db()as c:
        rows=[get_clip(c,int(cid))for cid in ids]if ids else [dict(r)for r in c.execute('SELECT * FROM clips WHERE rendered>0 AND trashed=0 ORDER BY id')]
    paths=[]
    for row in rows:
        if row['trashed']:continue
        if row['rendered']!=row['rev']and row['state']!='error':continue
        src=clip_file(row['id'],row['rendered'])
        if not src.is_file():continue
        title=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',row['title']).strip(' .')[:100]or'영상'
        dest=folder/f"{row['id']}-v{row['rendered']}_{title}.mp4"
        if not dest.exists()or dest.stat().st_size!=src.stat().st_size:
            tmp=dest.with_suffix('.partial');shutil.copy2(src,tmp);os.replace(tmp,dest)
        paths.append(str(dest))
    if ids and not paths:raise ValueError('새 편집본의 MP4 제작이 끝난 뒤 내보내세요.')
    return {'count':len(paths),'folder':str(folder)}

def copy_for_edit(cid):
    with db()as c:
        row=get_clip(c,int(cid))
        if not Path(row['path']).is_file():raise ValueError('원본 녹화를 다시 연결한 뒤 로컬 편집본을 만들 수 있습니다.')
        result=c.execute("INSERT INTO clips(source,start,end,title,reason,hold,edit_priority,edit_data)VALUES(?,?,?,?,?,1,?,?)",(row['source'],row['start'],row['end'],row['title'],row['reason']+' · 로컬 편집본',time.time(),row['edit_data']))
        return {'id':result.lastrowid}
