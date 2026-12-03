"""Deploy only shared-term adapters to known installations, preserving backups."""
import json,subprocess,shutil,datetime,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
targets=[('short-studio','media.py',Path.home()/'Desktop/ShortStudio-Windows-Live/ShortStudio'),('ow-autocut','user_terms.py',Path.home()/'AppData/Local/OWAutoCut/Program')]
stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S');report=[]
for app,name,dest in targets:
    if not(dest/name).is_file():report.append({'app':app,'deployed':False,'reason':'installation missing'});continue
    original=subprocess.check_output(['git','show',f'HEAD:apps/{app}/{name}'],cwd=ROOT).decode('utf-8-sig').replace('\r\n','\n')
    current=(dest/name).read_text('utf-8-sig').replace('\r\n','\n')
    source=ROOT/'apps'/app/name
    if current not in (original,source.read_text('utf-8-sig').replace('\r\n','\n')):
        report.append({'app':app,'deployed':False,'reason':'installation changed independently; preserved'});continue
    backup=dest/'.updates'/('studio_terms_'+stamp);backup.mkdir(parents=True,exist_ok=False)
    for n in (name,'studio_terms.py'):
        if(dest/n).exists():shutil.copy2(dest/n,backup/n)
    # Installation shim points to the shared library without global environment changes.
    shim="import importlib.util\nfrom pathlib import Path\nPATH=Path("+repr(str(ROOT/'shared/studio_shared.py'))+")\ndef module():\n    if not PATH.is_file():return None\n    s=importlib.util.spec_from_file_location('studio_shared',PATH);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m\ndef correct(text):\n    m=module();return m.correct(text) if m else text\ndef corrections():\n    m=module();return m.corrections() if m else {}\n"
    (dest/'studio_terms.py').write_text(shim,encoding='utf-8');shutil.copy2(source,dest/name)
    report.append({'app':app,'deployed':True,'restart_required':True,'backup':str(backup)})
out=ROOT/'local/studio/deployment.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
