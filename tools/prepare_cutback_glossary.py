"""Reuse the actual AutoCut glossary as reference; never invent a Cutback API."""
import argparse,hashlib,json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def prepare(dictionary,corrections,history,dest):
    source=json.loads(dictionary.read_text('utf-8-sig'))
    entries=source.get('entries',[]);names=sorted({r['canonical'].strip() for r in entries if isinstance(r.get('canonical'),str) and r['canonical'].strip()})
    rules=[];candidates=0
    for raw in corrections.read_text('utf-8-sig').splitlines():
        line=raw.strip()
        if line.startswith('?'):candidates+=1;continue
        if not line or line.startswith('#') or '->' not in line:continue
        before,after=map(str.strip,line.split('->',1))
        if not before or not after or after.startswith('['):continue
        # Recorded examples carry their context. Even a user-confirmed numeric or
        # ordinary-word change must not become an unconditional global replacement.
        rules.append({'before':before,'after':after,'scope':'overwatch-context-review','auto_replace':False})
    history_rows=0
    if history.is_file():
        for line in history.read_text('utf-8-sig').splitlines():
            if not line.strip():continue
            try:json.loads(line)
            except ValueError:continue
            history_rows+=1
    packet={'schema':1,'domain':'overwatch','purpose':'Cutback terminology reference, not an exact speech script or model weights','cutback_applied':False,'automatic_replacements':[],
            'sources':[{'path':str(p.resolve()),'sha256':sha(p)} for p in [dictionary,corrections]],
            'entries':entries,'confirmed_examples':rules,'unconfirmed_candidates_excluded':candidates,'review_history_rows':history_rows,
            'instructions':['실제 발화와 해당 장면의 문맥을 우선한다.','숫자·일반 단어·문장 축약을 전역 치환하지 않는다.','미확정 후보는 확정 용어로 취급하지 않는다.','전문 용어 입력 기능이 확인된 경우에만 사용하며 대본 입력란에 용어 목록을 넣지 않는다.','다른 게임 영상에는 오버워치 사전을 자동 적용하지 않는다.']}
    dest.mkdir(parents=True,exist_ok=True)
    (dest/'오버워치_인계자료.json').write_text(json.dumps(packet,ensure_ascii=False,indent=2),encoding='utf-8')
    (dest/'오버워치_단어목록.txt').write_text(', '.join(names)+'\n',encoding='utf-8-sig')
    guide='컷백용 오버워치 참고 자료\n\n'+ '\n'.join(packet['instructions'])+'\n\n이 파일을 만들었다고 컷백에 반영된 것은 아닙니다.\n\n검수한 교정 예시 (문맥 확인 후 사용):\n'+ '\n'.join(r['before']+' → '+r['after']for r in rules)+'\n'
    (dest/'교정_참고.txt').write_text(guide,encoding='utf-8-sig')
    return {'canonical_terms':len(names),'confirmed_examples':len(rules),'candidates_excluded':candidates,'review_history_rows':history_rows,'cutback_applied':False}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--learning',type=Path,default=Path.home()/'AppData/Local/OWAutoCut/학습데이터');parser.add_argument('--dictionary',type=Path);parser.add_argument('--output',type=Path,default=ROOT/'local/studio/cutback');args=parser.parse_args()
    installed=Path.home()/'AppData/Local/OWAutoCut/Program/dictionary.json'
    dictionary=args.dictionary or (installed if installed.is_file() else ROOT/'apps/ow-autocut/dictionary.json')
    print(json.dumps(prepare(dictionary,args.learning/'고유명사_보정목록.txt',args.learning/'자막_검수_수정기록.jsonl',args.output),ensure_ascii=True))
