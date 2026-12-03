"""Read-only source inventory: no deletion, no secret values in report."""
import hashlib, json, os, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOTS = [Path(r'D:\c-offload\worktrees\leaderboard-03ec33'), Path(r'D:\c-offload\worktrees\fable-design-cb2b2d'), Path(r'D:\c-offload\worktrees\game-dev-chat-c085e3'), Path(r'C:\Users\User\Desktop\git\owtics-da\.claude\worktrees\game-phase-3-wrap-up-a5e614')]
SKIP = {'.git', '.claude', '.aws', '.ssh', '.venv', 'venv', 'node_modules', '__pycache__', '.pytest_cache'}
def files(root):
    for parent, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP and not (Path(parent)/d).is_symlink()]
        for n in names:
            p = Path(parent)/n
            if n == '.git' or p.is_symlink(): continue
            yield p
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(4*1024*1024): h.update(b)
    return h.hexdigest()
def sensitive(p):
    n=p.name.lower()
    return n.startswith('.env') or any(x in n for x in ('credential', 'token.json', 'client_secret', 'oauth', 'cookies', 'secret_key')) or n.endswith(('.pem','.key','.sqlite','.sqlite3','.db'))
def main():
    target={}; errors=[]
    for p in files(REPO):
        if 'recovery-audit' in p.parts or sensitive(p): continue
        try: target.setdefault(sha(p),str(p.relative_to(REPO)))
        except OSError as e: errors.append({'path':str(p),'error':type(e).__name__})
    rows=[]
    for root in ROOTS:
        count=0
        for p in files(root):
            rel=p.relative_to(root)
            try:
                size=p.stat().st_size
                if sensitive(p): rows.append({'root':root.name,'path':str(rel),'bytes':size,'held':'private filename'}); continue
                digest=sha(p)
                rows.append({'root':root.name,'path':str(rel),'bytes':size,'sha256':digest,'existing':target.get(digest)})
                count+=1
            except OSError as e: errors.append({'path':str(p),'error':type(e).__name__})
        print(root.name, count, flush=True)
    out=REPO/'docs'/'recovery-audit';out.mkdir(exist_ok=True)
    (out/'inventory.json').write_text(json.dumps({'roots':[str(p) for p in ROOTS],'excluded_directories':sorted(SKIP),'files':rows,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
    unique={r['sha256']:r for r in rows if r.get('sha256') and not r.get('existing')}
    text_ext={'.js','.cjs','.mjs','.json','.md','.txt','.py','.html','.css','.csv','.ts','.tsx','.jsx','.yaml','.yml','.toml','.svg','.bat','.cmd','.ps1','.cs','.sql'}
    text=[r for r in unique.values() if Path(r['path']).suffix.lower() in text_ext]
    print(json.dumps({'files':len(rows),'existing':sum(bool(r.get('existing')) for r in rows),'unique_contents':len(unique),'unique_bytes':sum(r['bytes'] for r in unique.values()),'text_files':len(text),'text_bytes':sum(r['bytes'] for r in text),'errors':len(errors),'largest':sorted(unique.values(),key=lambda r:r['bytes'],reverse=True)[:8]},ensure_ascii=False),flush=True)
if __name__=='__main__': main()
