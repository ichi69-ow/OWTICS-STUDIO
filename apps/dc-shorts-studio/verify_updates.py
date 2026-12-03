"""Isolated update/rollback tests; no production folder writes."""
import hashlib,json,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
import updater as U

def package(path,files):
 manifest={'app_id':'dc-shorts-studio','format':1,'version':'9.9.9','files':{n:hashlib.sha256(v).hexdigest()for n,v in files.items()}}
 with zipfile.ZipFile(path,'w')as z:
  z.writestr('숏츠생성기/update-manifest.json',json.dumps(manifest))
  for n,v in files.items():z.writestr('숏츠생성기/'+n,v)

qa=Path(__file__).resolve().parent/'_qa/updates';qa.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='shorts_update_test_',dir=qa)as temp:
 root=Path(temp)/'업데이트 시험 (사용 중인 폴더)';root.mkdir()
 for folder in ['data','output','shorts_src','.합격','.venv']:(root/folder).mkdir()
 (root/'app.py').write_text('OLD = True\n',encoding='utf-8')
 keep={'data/settings.json':b'{"font_tracking":-10}','data/secrets.json':b'{"key":"private-test-only"}','output/finished.mp4':b'movie','shorts_src/original.txt':b'original','.venv/keep':b'env','.합격/selected.mp4':b'passed'}
 for name,body in keep.items():(root/name).write_bytes(body)
 import sqlite3
 with __import__('contextlib').closing(sqlite3.connect(root/'data/studio.sqlite3'))as db:db.execute('CREATE TABLE progress (page INTEGER)');db.execute('INSERT INTO progress VALUES (500)');db.commit()
 files={'app.py':b'NEW = True\n','studio/store.py':b'SCHEMA = 2\n','web/index.html':b'<html>new</html>','version.json':json.dumps({'version':'9.9.9'}).encode()}
 archive=Path(temp)/'update.zip';package(archive,files)
 assert U.install(archive,root,False)=='9.9.9'
 for n,v in keep.items():assert(root/n).read_bytes()==v
 with __import__('contextlib').closing(sqlite3.connect(root/'data/studio.sqlite3'))as db:assert db.execute('SELECT page FROM progress').fetchone()[0]==500
 (root/'output/new_after_update.mp4').write_bytes(b'new')
 U.rollback(root,False);assert(root/'app.py').read_text()=='OLD = True\n';assert not(root/'studio/store.py').exists();assert(root/'output/new_after_update.mp4').read_bytes()==b'new'
 # Corruption is rejected before any code changes.
 with zipfile.ZipFile(archive,'a')as z:z.writestr('숏츠생성기/app.py',b'TAMPERED=True')
 try:U.install(archive,root,False);raise AssertionError('accepted corrupt ZIP')
 except ValueError:pass
 assert(root/'app.py').read_text()=='OLD = True\n'
 # Partial copy failures restore already copied code.
 package(archive,files);original=U.atomic_copy;counter=[0]
 def fail_once(source,dest):
  counter[0]+=1
  if counter[0]==2:raise OSError('simulated copy failure')
  original(source,dest)
 with patch.object(U,'atomic_copy',fail_once):
  try:U.install(archive,root,False);raise AssertionError('ignored copy failure')
  except OSError:pass
 assert(root/'app.py').read_text()=='OLD = True\n'
 assert not(root/'studio/store.py').exists()
 for n in ['../data/x','/app.py','C:/app.py','studio/../../data/settings.json','data/secrets.json','.venv/code.py','studio\\bad.py']:assert not U.allowed(n),n
 for n,v in keep.items():assert(root/n).read_bytes()==v
 print(json.dumps({'install':'PASS','rollback_code_only':'PASS','db_and_keys_preserved':'PASS','new_work_after_update_preserved':'PASS','damaged_zip_rejected':'PASS','copy_failure_restored':'PASS','path_guard':'PASS'}))
