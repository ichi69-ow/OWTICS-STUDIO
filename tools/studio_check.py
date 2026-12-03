"""Small cross-app checks. No model downloads, paid calls or uploads."""
import ast,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def check():
    results=[]
    for app in ('short-studio','dc-shorts-studio','ow-autocut','midseason-editor','studio-hub'):
        files=[p for p in (ROOT/'apps'/app).rglob('*.py') if not set(p.parts)&{'.venv','__pycache__','.runtime','.speech','.models'}]
        errors=[]
        for p in files:
            try:ast.parse(p.read_text('utf-8-sig'))
            except (SyntaxError,UnicodeError) as e:errors.append(str(p.relative_to(ROOT))+': '+str(e))
        results.append(dict(app=app,stage='Python 구문',passed=not errors,files=len(files),errors=errors))
    r=subprocess.run([sys.executable,str(ROOT/'projects/media-library/usage_examples.py')],capture_output=True,text=True)
    results.append(dict(app='media-library',stage='사용량 집계 예제',passed=r.returncode==0,detail=r.stdout[-2000:] if r.returncode==0 else r.stderr[-2000:]))
    return results
if __name__=='__main__':
    results=check();print(json.dumps(results,ensure_ascii=False,indent=2));sys.exit(0 if all(x['passed']for x in results)else 1)
