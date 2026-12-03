"""Local, bounded versions of a user's subtitle review file."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

from core import save_json

MAX_VERSIONS=40

def history_dir(srt_path):return Path(srt_path).parent/'caption_history'

def list_versions(srt_path):
    folder=history_dir(srt_path);index=folder/'index.json'
    try:data=json.loads(index.read_text(encoding='utf-8'))
    except (OSError,ValueError):data=[]
    valid=[]
    for item in data if isinstance(data,list) else []:
        if not isinstance(item,dict):continue
        name=str(item.get('file',''))
        path=(folder/name).resolve()
        if path.parent==folder.resolve() and path.is_file():valid.append(item)
    return sorted(valid,key=lambda item:item.get('saved_at',''),reverse=True)

def capture_version(srt_path,reason='저장'):
    source=Path(srt_path)
    if not source.is_file():return None
    folder=history_dir(source);folder.mkdir(parents=True,exist_ok=True)
    versions=list_versions(source);content=source.read_bytes();digest=hashlib.sha256(content).hexdigest()
    if versions and versions[0].get('sha256')==digest:return versions[0]
    stamp=datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f')
    safe_reason=re.sub(r'[^가-힣A-Za-z0-9_-]+','_',reason).strip('_')[:24] or '저장'
    filename=f'{stamp}_{safe_reason}.srt';target=folder/filename;temporary=folder/(filename+'.tmp')
    shutil.copyfile(source,temporary);os.replace(temporary,target)
    review_source=source.parent/'proofread_indices.json';review_name=filename[:-4]+'.review.json'
    if review_source.is_file():
        review_target=folder/review_name;review_tmp=folder/(review_name+'.tmp')
        shutil.copyfile(review_source,review_tmp);os.replace(review_tmp,review_target)
    else:review_name=''
    try:
        from core import read_srt
        cue_count=len(read_srt(source))
    except Exception:cue_count=0
    item={'file':filename,'saved_at':datetime.now().astimezone().isoformat(timespec='seconds'),
          'reason':reason,'sha256':digest,'captions':cue_count,'review_file':review_name}
    versions=[item]+versions
    for old in versions[MAX_VERSIONS:]:
        old_path=folder/str(old.get('file',''))
        if old_path.parent.resolve()==folder.resolve():
            try:old_path.unlink()
            except OSError:pass
        review_name=str(old.get('review_file',''));review_path=(folder/review_name).resolve() if review_name else None
        if review_path and review_path.parent==folder.resolve():
            try:review_path.unlink()
            except OSError:pass
    versions=versions[:MAX_VERSIONS]
    save_json(folder/'index.json',versions)
    return item

def restore_version(srt_path,item):
    source=Path(srt_path);folder=history_dir(source)
    name=str(item.get('file',''));snapshot=(folder/name).resolve()
    if snapshot.parent!=folder.resolve() or not snapshot.is_file():raise ValueError('선택한 자막 저장본을 찾지 못했습니다.')
    from core import read_srt,write_srt
    rows=read_srt(snapshot)
    capture_version(source,'복구 직전')
    write_srt(source,rows)
    review_name=str(item.get('review_file',''))
    review_path=(folder/review_name).resolve() if review_name else None
    target_review=source.parent/'proofread_indices.json'
    if review_path and review_path.parent==folder.resolve() and review_path.is_file():
        temporary=target_review.with_suffix('.json.tmp');shutil.copyfile(review_path,temporary);os.replace(temporary,target_review)
    else:save_json(target_review,[])
    capture_version(source,'복구된 저장본')
    return len(rows)
