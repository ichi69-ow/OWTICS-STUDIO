"""Confirmed terminology only; no design, network or automatic learning."""
import json, os, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def corrections():
    p=Path(os.getenv('OWTICS_SHARED_TERMS', str(ROOT/'local/studio/terms.json')))
    try:
        rows=json.loads(p.read_text(encoding='utf-8'))
        return {r['before']:r['after'] for r in rows if r.get('confirmed') and r.get('before') and r.get('after')}
    except FileNotFoundError:return {}
def correct(text):
    rules=corrections()
    if not rules:return text
    # Single pass, so A->B and B->C do not accidentally cascade.
    return re.sub('|'.join(re.escape(k) for k in sorted(rules,key=len,reverse=True)),lambda m:rules[m[0]],str(text))
