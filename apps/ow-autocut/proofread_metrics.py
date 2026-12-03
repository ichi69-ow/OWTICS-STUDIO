"""Evaluate glossary corrections against text the user actually fixed."""
import json
import re
from pathlib import Path

def normalize(text):return re.sub(r'[^a-z0-9가-힣]','',str(text).lower())

def edit_distance(first,second):
    """Levenshtein distance using bounded row memory."""
    if len(first)<len(second):first,second=second,first
    previous=list(range(len(second)+1))
    for i,left in enumerate(first,1):
        current=[i]
        for j,right in enumerate(second,1):
            current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(left!=right)))
        previous=current
    return previous[-1]

def apply_rules(text,rules):
    result=str(text)
    for old,new in sorted(rules.items(),key=lambda item:-len(str(item[0]))):
        old=str(old);new=str(new)
        if old and new:result=result.replace(old,new)
    return result

def evaluate_history(history_path,rules=None,dictionary=None):
    records=[];path=Path(history_path)
    if path.is_file():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            try:record=json.loads(line)
            except (ValueError,TypeError):continue
            if isinstance(record,dict):records.append(record)
    spelling=[item for item in records if item.get('edit_type')=='spelling_correction'
              and item.get('before') and item.get('after')]
    rules=rules or {};dictionary=dictionary or {}
    total_reference=total_before=total_fixed=0;improved=regressed=0
    entity_names=[]
    for entry in dictionary.get('entries',[]):
        if entry.get('category') in {'player_or_staff','hero','team','map','skill','ability','user'}:
            value=normalize(entry.get('canonical',''))
            if len(value)>=2:entity_names.append(value)
    unique_entities=list(dict.fromkeys(entity_names))
    term_total=term_before=term_fixed=0
    for item in spelling:
        before=normalize(item['before']);reference=normalize(item['after'])
        fixed=normalize(apply_rules(item['before'],rules))
        if not reference:continue
        old_distance=edit_distance(before,reference);new_distance=edit_distance(fixed,reference)
        total_before+=old_distance;total_fixed+=new_distance;total_reference+=len(reference)
        improved+=new_distance<old_distance;regressed+=new_distance>old_distance
        present=[name for name in unique_entities if name in reference]
        term_total+=len(present)
        term_before+=sum(name in before for name in present)
        term_fixed+=sum(name in fixed for name in present)
    return {
        'sample_count':len(spelling),'edit_history_count':len(records),
        'cer_before_percent':round(100*total_before/total_reference,3) if total_reference else None,
        'cer_with_current_rules_percent':round(100*total_fixed/total_reference,3) if total_reference else None,
        'spell_samples_improved':improved,'spell_samples_regressed':regressed,
        'proper_name_samples':term_total,
        'proper_name_exact_before_percent':round(100*term_before/term_total,2) if term_total else None,
        'proper_name_exact_with_rules_percent':round(100*term_fixed/term_total,2) if term_total else None,
        'scope':'사용자가 실제로 수정한 자막만 평가합니다. 수정하지 않은 문장 전체의 정확도를 뜻하지 않습니다.'}

def format_metrics(metrics):
    count=metrics.get('sample_count',0)
    if not count:return '아직 평가할 맞춤법 교정 표본이 없습니다. 자막 검수 후 교정 기록이 쌓이면 여기서 비교할 수 있습니다.'
    before=metrics.get('cer_before_percent');after=metrics.get('cer_with_current_rules_percent')
    before_text=f'{before:.3f}%' if before is not None else '자료 없음'
    after_text=f'{after:.3f}%' if after is not None else '자료 없음'
    names=metrics.get('proper_name_samples',0)
    name_before=metrics.get('proper_name_exact_before_percent');name_after=metrics.get('proper_name_exact_with_rules_percent')
    if names:
        entity_line=f'\n고유명사 정확 표기: {name_before:.1f}% → {name_after:.1f}% ({names}개 표본)'
    else:entity_line='\n고유명사 표본은 아직 없습니다.'
    return (f'교정된 자막 {count}줄에서 비교\n문자 오류율(CER): {before_text} → 현재 교정목록 적용 {after_text}'
            f'\n개선된 줄 {metrics.get("spell_samples_improved",0)} · 나빠진 줄 {metrics.get("spell_samples_regressed",0)}'
            f'{entity_line}\n\n{metrics.get("scope","")}')
