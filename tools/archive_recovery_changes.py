"""Preserve changed files in verified ZIPs; never deletes originals."""
import json,re,zipfile,hashlib
from pathlib import Path
from audit_recovery import REPO,sha
data=json.loads((REPO/'docs/recovery-audit/inventory.json').read_text(encoding='utf-8'))
changes=json.loads((REPO/'docs/recovery-audit/changes.json').read_text(encoding='utf-8'))
roots={Path(p).name:Path(p) for p in data['roots']}
out=REPO/'projects/recovered-worktrees';out.mkdir(exist_ok=True)
pattern=re.compile(rb'(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|AIza[0-9A-Za-z_-]{30,}')
manifest=[];held=[]
for name,root in roots.items():
    rows=[r for r in changes['changes'] if r['root']==name and not r.get('existing')]
    zpath=out/(name+'.zip')
    with zipfile.ZipFile(zpath,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for r in rows:
            p=root/r['path'];blob=p.read_bytes()
            if hashlib.sha256(blob).hexdigest()!=r['sha256']: raise RuntimeError('Source changed: '+str(p))
            if pattern.search(blob): held.append({'root':name,'path':r['path'],'reason':'credential-like content; excluded'});continue
            z.writestr(r['path'].replace('\\','/'),blob)
    with zipfile.ZipFile(zpath) as z:
        if z.testzip():raise RuntimeError('ZIP checksum failed')
        bypath={r['path'].replace('\\','/'):r for r in rows}
        for entry in z.infolist():
            r=bypath[entry.filename]
            if hashlib.sha256(z.read(entry)).hexdigest()!=r['sha256']:raise RuntimeError('ZIP content mismatch')
    manifest.append({'root':name,'baseline_commit':changes['heads'][name],'archive':str(zpath.relative_to(REPO)),'sha256':sha(zpath),'bytes':zpath.stat().st_size,'entries':len(zipfile.ZipFile(zpath).infolist())})
(REPO/'docs/recovery-audit/archives.json').write_text(json.dumps({'archives':manifest,'held':held},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'archives':manifest,'held_count':len(held)},ensure_ascii=False),flush=True)
