import hashlib,json,subprocess
from pathlib import Path
from audit_recovery import REPO

data=json.loads((REPO/'docs/recovery-audit/inventory.json').read_text(encoding='utf-8'))
base=Path(r'C:\Users\User\Desktop\git\owtics-da\.git\worktrees')
roots={Path(p).name:Path(p) for p in data['roots']}
trees={}; heads={}
for name in roots:
    heads[name]=subprocess.check_output(['git','--git-dir='+str(base/name),'rev-parse','HEAD'],text=True).strip()
    raw=subprocess.check_output(['git','--git-dir='+str(base/name),'ls-tree','-rlz','HEAD'])
    tree={}
    for item in raw.split(b'\0'):
        if not item: continue
        meta,path=item.split(b'\t',1)
        mode,typ,oid,size=meta.split()
        if typ==b'blob': tree[path.decode('utf-8','surrogateescape')]=(oid.decode(),int(size))
    trees[name]=tree
changes=[]; backed=0
for r in data['files']:
    if not r.get('sha256'): continue
    name=r['root']; rel=r['path'].replace('\\','/'); entry=trees[name].get(rel)
    baseline=False
    if entry and entry[1]==r['bytes']:
        p=roots[name]/r['path']; h=hashlib.sha1();h.update(('blob '+str(r['bytes'])+'\0').encode())
        with p.open('rb') as f:
            while b:=f.read(4*1024*1024): h.update(b)
        baseline=h.hexdigest()==entry[0]
    if baseline: backed+=1
    else: changes.append(r)
out={'heads':heads,'unchanged_baseline_files':backed,'changes':changes,'deleted_from_baseline':{name:[p for p in tree if not (roots[name]/p).exists()] for name,tree in trees.items()}}
(REPO/'docs/recovery-audit/changes.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
unique={r['sha256']:r for r in changes if not r.get('existing')}
print(json.dumps({'baseline_files':backed,'changed_or_untracked':len(changes),'unique_changes':len(unique),'bytes':sum(r['bytes'] for r in unique.values()),'by_root':{n:sum(r['root']==n for r in changes) for n in roots},'largest':sorted(unique.values(),key=lambda r:r['bytes'],reverse=True)[:6]},ensure_ascii=False),flush=True)
