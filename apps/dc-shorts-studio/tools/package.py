from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0,str(ROOT))
from updater import allowed

def build(dest,full=False):
    version=json.loads((ROOT/'version.json').read_text(encoding='utf-8'))['version']
    code={p.relative_to(ROOT).as_posix():p for p in ROOT.rglob('*') if p.is_file() and '__pycache__'not in p.parts and allowed(p.relative_to(ROOT).as_posix())}
    if not full:code={n:p for n,p in code.items()if not n.startswith('bin/')}
    manifest={'app_id':'dc-shorts-studio','format':1,'version':version,'files':{n:hashlib.sha256(p.read_bytes()).hexdigest()for n,p in code.items()}}
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=6)as z:
        for name,path in code.items():z.write(path,'숏츠생성기/'+name)
        z.writestr('숏츠생성기/update-manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        if full:
            for p in (ROOT/'shorts_src').rglob('*'):
                if p.is_file():z.write(p,'숏츠생성기/'+p.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(dest)as z:assert z.testzip()is None
    print(json.dumps({'file':str(dest),'version':version,'code_files':len(code),'mb':round(Path(dest).stat().st_size/1024**2,1)}))

if __name__=='__main__':
    build(ROOT.parent/'숏츠생성기_업데이트.zip')
    build(ROOT.parent/'숏츠생성기_업데이트지원_전체.zip',full=True)
