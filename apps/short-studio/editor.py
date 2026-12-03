import json
from extend_captions import added_ranges
import re
import time
from pathlib import Path
from store import db, get_clip

def interpret(text,clip):
    text=text.strip()
    start,end,title=clip["start"],clip["end"],clip["title"]
    tag=re.search(r"제목(?:은|을|를)?\s*[:=]?\s*",text)
    trim=text[:tag.start()] if tag else text
    if tag:
        tail=text[tag.end():].strip()
        quote=re.match(r"""['"‘“](.*?)['"’”]""",tail)
        name=quote[1] if quote else re.sub(r"\s*(?:으?로\s*)?(?:바꿔(?:줘)?|변경(?:해줘)?|수정(?:해줘)?)\s*[.!]?$","",tail)
        name=name.strip(" .,\t")
        if not name or len(name)>100 or any(x in name for x in "<>"):
            raise ValueError("새 제목을 1~100자로 적어줘. 예: 제목은 ‘오늘 최고의 돌진’으로 바꿔")
        title=name
    trim=trim.strip(" ,.!\t")
    if trim:
        n=re.search(r"(\d+(?:\.\d+)?)\s*초",trim)
        front=bool(re.search("앞|시작|처음",trim))
        back=bool(re.search("뒤|끝|마지막",trim))
        if front==back or not n or len(re.findall(r"\d+(?:\.\d+)?\s*초",trim))!=1:
            raise ValueError("예: ‘뒤에 2초 더’, ‘앞 3초 줄여’, ‘제목은 …’. 앞뒤 길이를 각각 바꿀 때는 한 번씩 입력해줘.")
        delta=float(n[1])
        shorter=bool(re.search("줄|잘라|빼|당겨|삭제|제거|짧",trim))
        if shorter:delta=-delta
        if front:start=round(max(0,start-delta),2)
        else:end=round(min(clip["duration"],end+delta),2)
    if not trim and not tag:raise ValueError("편집 지시를 입력해줘.")
    if end-start<1:raise ValueError("편집 후 길이는 1초 이상이어야 해.")
    if (start,end,title)==(clip["start"],clip["end"],clip["title"]):raise ValueError("바뀐 내용이 없어. 원본의 시작과 끝도 확인해줘.")
    return start,end,title

def edit(cid,rev,cmd):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=get_clip(c,cid)
        if row['trashed']:raise ValueError('휴지통에서 먼저 복구하세요.')
        if not Path(row["path"]).is_file():raise ValueError("원본 파일을 다시 연결해야 편집할 수 있습니다. 기존 완성 MP4는 내보낼 수 있습니다.")
        if row["rev"]!=rev:raise ValueError("버전이 바뀌었어. 새로고침 후 다시 시도해줘.")
        if row["session"] or row["state"] in ("uploading","sent","uncertain"):
            raise ValueError("이미 유튜브로 전송이 시작된 클립이야.")
        if re.search(r"되돌|취소|원래대로",cmd) and not re.search(r"제목(?:은|을)\s*['\"‘“]",cmd):
            timing=bool(re.search(r"길이|시간|컷",cmd))
            where="AND (start != ? OR end != ?)" if timing else ""
            params=(cid,row["start"],row["end"]) if timing else (cid,)
            old=c.execute("SELECT * FROM edits WHERE clip=? "+where+" ORDER BY id DESC LIMIT 1",params).fetchone()
            if not old:raise ValueError("되돌릴 이전 편집이 없어.")
            a,b,title=old["start"],old["end"],row["title"] if timing else old["title"]
        else:a,b,title=interpret(cmd,row)
        data=json.loads(row.get('edit_data')or'{}')
        if data.get('sequence')is not None:
            seq=data['sequence']
            if a<row['start']:seq.insert(0,{'id':'extend-front-'+str(time.time_ns()),'start':a,'end':row['start'],'gap':False})
            if b>row['end']:seq.append({'id':'extend-back-'+str(time.time_ns()),'start':row['end'],'end':b,'gap':False})
            data['sequence']=[{**s,'start':max(a,s['start']),'end':min(b,s['end'])}for s in seq if min(b,s['end'])>max(a,s['start'])]
            if not data['sequence']:raise ValueError('해당 원본 구간에 남아 있는 컷이 없습니다. 타임라인에서 구간을 추가하세요.')
        data['pending_captions']=added_ranges(a,b,row['start'],row['end'],data.get('pending_captions',[]))
        c.execute('UPDATE clips SET edit_data=? WHERE id=?',(json.dumps(data,ensure_ascii=False),cid))
        c.execute("INSERT INTO edits(clip,start,end,title) VALUES(?,?,?,?)",(cid,row["start"],row["end"],row["title"]))
        c.execute("""UPDATE clips SET start=?,end=?,title=?,rev=rev+1,state='render',note='',attempts=0,
                     retry_at=0,slot='',approved_rev=0,hold=1,edit_priority=? WHERE id=?""",(a,b,title,time.time(),cid))
        return {"rev":rev+1,"start":a,"end":b,"title":title}
