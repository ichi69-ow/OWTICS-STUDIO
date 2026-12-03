"""Persistent, user-editable proper-noun corrections and review candidates."""
from pathlib import Path
import re
import os
import difflib
import json
import shutil
from datetime import datetime

def normalize(text):
    return re.sub(r'[^a-z0-9가-힣]','',text.lower())

def ensure_file(path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        path.write_text(
            '# 고유명사 표기 메모장\n'
            '# 확정된 교정은 "잘못 인식된 이름 -> 올바른 이름" 형식으로 적으세요.\n'
            '# 교정은 다음 작업의 음성 인식 힌트와 자막에 함께 적용됩니다.\n'
            '압슬라 -> 앞슬라\n'
            '플옵퍼 -> 프로퍼\n'
            '\n# 미확정 후보는 작업할 때마다 아래에 자동 누적됩니다.\n'
            '# 후보를 확정하려면 해당 줄을 "잘못 인식된 이름 -> 올바른 이름"으로 바꾸세요.\n',
            encoding='utf-8')
    return path

def ensure_shared_file(legacy_path=None):
    """Use a learning file beside the app so copying the app carries corrections."""
    override=os.environ.get('OWAUTOCUT_LEARNING_DIR')
    shared_dir=Path(override) if override else Path(__file__).resolve().parent.parent/'학습데이터'
    shared_dir.mkdir(parents=True,exist_ok=True)
    shared_path=shared_dir/'고유명사_보정목록.txt'
    legacy_path=Path(legacy_path) if legacy_path else None
    if not shared_path.exists() and legacy_path and legacy_path.is_file():
        shutil.copy2(legacy_path,shared_path)
    ensure_file(shared_path)
    if legacy_path and legacy_path.is_file() and legacy_path.resolve()!=shared_path.resolve():
        shared_corrections,shared_candidates=read_file(shared_path)
        legacy_corrections,legacy_candidates=read_file(legacy_path)
        additions=[(old,new) for old,new in legacy_corrections.items() if old not in shared_corrections]
        new_candidates=[term for key,term in legacy_candidates.items() if key not in shared_candidates]
        if additions or new_candidates:
            current=shared_path.read_text(encoding='utf-8-sig').rstrip()
            if additions:
                current+='\n\n# 이전 PC의 검수 보정 통합\n'+'\n'.join(f'{old} -> {new}' for old,new in additions)
            if new_candidates:
                current+='\n\n# 이전 PC의 미확정 후보 통합\n'+'\n'.join(f'? {term}' for term in new_candidates)
            tmp=shared_path.with_suffix(shared_path.suffix+'.tmp')
            tmp.write_text(current+'\n',encoding='utf-8');os.replace(tmp,shared_path)
        legacy_history=legacy_path.with_name('자막_검수_수정기록.jsonl')
        shared_history=shared_path.with_name('자막_검수_수정기록.jsonl')
        if legacy_history.is_file():
            seen=set()
            if shared_history.is_file():
                for line in shared_history.read_text(encoding='utf-8-sig').splitlines():
                    try:
                        item=json.loads(line)
                        seen.add((item.get('source',''),round(float(item['start']),3),round(float(item['end']),3),item.get('before',''),item.get('after','')))
                    except (ValueError,TypeError,KeyError):continue
            with shared_history.open('a',encoding='utf-8') as stream:
                for line in legacy_history.read_text(encoding='utf-8-sig').splitlines():
                    try:
                        item=json.loads(line)
                        key=(item.get('source',''),round(float(item['start']),3),round(float(item['end']),3),item.get('before',''),item.get('after',''))
                    except (ValueError,TypeError,KeyError):continue
                    if key not in seen:stream.write(json.dumps(item,ensure_ascii=False)+'\n');seen.add(key)
    return shared_path

def read_file(path):
    path=ensure_file(path)
    corrections={}; candidates={}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        text=line.strip()
        if not text or text.startswith('#'):continue
        if '->' in text and not text.startswith('?'):
            old,new=(part.strip() for part in text.split('->',1))
            if old and new and not new.startswith('['):corrections[old]=new
        elif text.startswith('?'):
            parts=[part.strip() for part in text[1:].split('|')]
            if parts and parts[0]:candidates[normalize(parts[0])]=parts[0]
    from studio_terms import corrections as studio_corrections
    # App-local confirmed choices take precedence over the shared dictionary.
    corrections={**studio_corrections(),**corrections}
    return corrections,candidates

def apply_to_dictionary(dictionary,path):
    corrections,_=read_file(path)
    dictionary.setdefault('replacements',{}).update(corrections)
    items=dictionary.setdefault('entries',[])
    for old,new in corrections.items():
        target=next((e for e in items if normalize(e.get('canonical',''))==normalize(new)),None)
        if target is None:
            target=dict(canonical=new,aliases=[],category='user')
            items.append(target)
        aliases=target.setdefault('aliases',[])
        if old not in aliases and old!=new:aliases.append(old)
    return dictionary

def append_candidates(path,items,dictionary):
    """Append new uncertain names and add first/last timestamps to open items."""
    path=ensure_file(path); text=path.read_text(encoding='utf-8-sig')
    lines=text.splitlines(); corrections,open_candidates=read_file(path)
    known={normalize(name) for entry in dictionary.get('entries',[])
           for name in [entry.get('canonical','')]+entry.get('aliases',[])}
    known.update(normalize(name) for name in corrections)
    indices={}
    for i,line in enumerate(lines):
        value=line.strip()
        if value.startswith('?'):
            name=value[1:].split('|',1)[0].strip()
            if name:indices[normalize(name)]=i
    changed=False
    for item in items:
        term=str(item.get('term','')).strip(); key=normalize(term)
        if len(key)<2 or key in known:continue
        seconds=max(0,int(float(item.get('start',0))))
        stamp=f'{seconds//3600:02d}:{seconds%3600//60:02d}:{seconds%60:02d}'
        if key in indices:
            i=indices[key]; parts=[p.strip() for p in lines[i].strip()[1:].split('|')]
            stamps=parts[1].split(',') if len(parts)>1 else []
            stamps=[s.strip() for s in stamps if s.strip()]
            if stamp not in stamps:
                stamps=(stamps+[stamp])[-8:]
                lines[i]=f'? {term} | {", ".join(stamps)}';changed=True
        else:
            lines.append(f'? {term} | {stamp}');indices[key]=len(lines)-1;changed=True
    if changed:
        tmp=path.with_suffix(path.suffix+'.tmp')
        tmp.write_text('\n'.join(lines).rstrip()+'\n',encoding='utf-8')
        os.replace(tmp,path)
    return sum(1 for item in items if normalize(str(item.get('term',''))) not in known)

def learn_proofread_edits(original_rows,corrected_rows,candidate_items,path,dictionary=None,source=''):
    """Record edits by kind; learn spelling fixes, never deletions or rewrites."""
    path=ensure_file(path); existing,_=read_file(path)
    flagged={normalize(str(item.get('term',''))) for item in candidate_items}
    known_names=set()
    for entry in (dictionary or {}).get('entries',[]):
        for name in [entry.get('canonical','')]+entry.get('aliases',[]):
            value=normalize(str(name))
            if len(value)>=2:known_names.add(value)
    original={(round(row['start'],3),round(row['end'],3)):row for row in original_rows}
    learned={};edits=[];seen_corrected=set()
    for row in corrected_rows:
        key=(round(row['start'],3),round(row['end'],3))
        prior=original.get(key)
        if prior is None:continue
        seen_corrected.add(key)
        if prior['text']==row['text']:continue
        old_words=re.findall(r'[가-힣A-Za-z0-9]+',prior['text'])
        new_words=re.findall(r'[가-힣A-Za-z0-9]+',row['text'])
        opcodes=difflib.SequenceMatcher(None,old_words,new_words,autojunk=False).get_opcodes()
        tags={tag for tag,i1,i2,j1,j2 in opcodes}
        if old_words==new_words:edit_kind='format_or_spacing'
        elif 'replace' in tags and not tags.intersection({'delete','insert'}):edit_kind='spelling_correction'
        elif 'replace' in tags:edit_kind='mixed_rewrite'
        elif 'delete' in tags and 'insert' not in tags:edit_kind='shortening'
        elif 'insert' in tags and 'delete' not in tags:edit_kind='expansion'
        else:edit_kind='rewrite'
        edits.append(dict(source=source,start=row['start'],end=row['end'],
                          before=prior['text'],after=row['text'],edit_type=edit_kind))
        # Only clean lexical replacements are reusable. A shortened or rewritten
        # sentence may be an editorial choice, so never turn it into an ASR rule.
        if edit_kind!='spelling_correction':continue
        for tag,i1,i2,j1,j2 in opcodes:
            if tag!='replace' or i2-i1!=1 or not 1<=j2-j1<=3:continue
            old,new=old_words[i1],' '.join(new_words[j1:j2]);old_key,new_key=normalize(old),normalize(new)
            if len(old_key)<2 or len(new_key)<2 or old_key==new_key:continue
            was_flagged=any(key==old_key or (len(key)-len(old_key)<=4 and (key.startswith(old_key) or old_key.startswith(key))) for key in flagged)
            corrected_to_known_name=new_key in known_names
            likely_spelling_fix=(len(old_key)>=3 and difflib.SequenceMatcher(None,old_key,new_key).ratio()>=.55)
            if not (was_flagged or corrected_to_known_name or likely_spelling_fix):continue
            if old in existing and existing[old]!=new:continue
            if old not in existing:learned[old]=new
    # Keep explicit cue removals as editorial feedback, separate from typo learning.
    for key,prior in original.items():
        if key in seen_corrected:continue
        edits.append(dict(source=source,start=prior['start'],end=prior['end'],
                          before=prior['text'],after='',edit_type='deleted'))
    if learned:
        current=path.read_text(encoding='utf-8-sig').rstrip()
        addition='\n\n# 자막 검수에서 확인해 다음 작업에 자동 적용하는 교정\n'+'\n'.join(f'{old} -> {new}' for old,new in sorted(learned.items()))+'\n'
        tmp=path.with_suffix(path.suffix+'.tmp')
        tmp.write_text(current+addition,encoding='utf-8');os.replace(tmp,path)
    if edits:
        history=path.with_name('자막_검수_수정기록.jsonl')
        seen=set();recorded=0
        if history.is_file():
            for line in history.read_text(encoding='utf-8-sig').splitlines():
                try:
                    item=json.loads(line)
                    seen.add((item.get('source',''),round(float(item['start']),3),round(float(item['end']),3),item.get('before',''),item.get('after','')))
                except (ValueError,TypeError,KeyError):continue
        with history.open('a',encoding='utf-8') as stream:
            for item in edits:
                key=(item['source'],round(float(item['start']),3),round(float(item['end']),3),item['before'],item['after'])
                if key in seen:continue
                item['recorded_at']=datetime.now().astimezone().isoformat(timespec='seconds')
                stream.write(json.dumps(item,ensure_ascii=False)+'\n');seen.add(key);recorded+=1
    else:recorded=0
    return [dict(from_name=old,to_name=new) for old,new in learned.items()],recorded

