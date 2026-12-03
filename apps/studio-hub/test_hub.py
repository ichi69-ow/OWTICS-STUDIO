import importlib.util,json,os,sqlite3,tempfile,unittest,sys,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import core
import app
class HubTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.patch=patch.object(core,'DATA',self.root/'data');self.patch.start();self.addCleanup(self.patch.stop)
        self.src=self.root/'hit.wav';self.src.write_bytes(b'fixture-audio');self.aid=core.register(self.src,'승리')
    def body(self,rev=1):
        return {'schema':1,'work_id':'A','revision':rev,'fps':[60000,1001],'output_path':str(self.output),'output_hash':core.digest(self.output),'placements':[dict(asset_id=self.aid,group_id='g1',in_frame=0,out_frame=10,source_in=0,source_out=10),dict(asset_id=self.aid,group_id='g1',in_frame=10,out_frame=20,source_in=10,source_out=20),dict(asset_id=self.aid,group_id='g2',in_frame=30,out_frame=40,source_in=0,source_out=10)]}
    @property
    def output(self):
        p=self.root/'out.mp4'
        if not p.exists():p.write_bytes(b'fixture-output-for-hash-validation')
        return p
    def test_renamed_asset_same_identity(self):
        p=self.root/'renamed.wav';self.src.rename(p);self.assertEqual(core.register(p),self.aid)
        row=core.assets('승리')[0];self.assertTrue(row['available']);self.assertEqual(len(row['paths']),2)
    def test_replaced_path_gets_new_identity(self):
        self.src.write_bytes(b'replaced-audio');new=core.register(self.src)
        self.assertNotEqual(new,self.aid)
        rows={r['id']:r for r in core.assets()}
        self.assertFalse(rows[self.aid]['available']);self.assertEqual(rows[new]['paths'],[str(self.src.resolve())])
    def test_revision_usage_and_stale_review(self):
        body=self.body();core.manifest(body,False);self.assertEqual(core.assets()[0]['works'],0)
        core.manifest(body,True);core.manifest(body,True);self.assertEqual(core.assets()[0]['appearances'],2)
        draft=self.body(2);draft['placements']=[];core.manifest(draft,False);self.assertEqual(core.assets()[0]['appearances'],2)
        core.manifest(draft,True);self.assertEqual(core.assets()[0]['works'],0)
        with self.assertRaises(ValueError):core.manifest(self.body(2),True)
        bad=self.body(3);bad['output_hash']='0'*64
        with self.assertRaises(ValueError):core.manifest(bad,True)
    def test_bad_contract(self):
        for mutate in [lambda b:b.update(fps=[0,1]),lambda b:b['placements'][0].update(in_frame=-1),lambda b:b['placements'][0].update(asset_id='missing')]:
            b=self.body();mutate(b)
            with self.assertRaises(ValueError):core.manifest(b)
        for bad in [[],{'schema':1,'work_id':'A','revision':1,'fps':[60,1],'placements':[None]}]:
            with self.assertRaises(ValueError):core.manifest(bad)
    def test_dictionary_single_pass_and_local_override(self):
        core.save_terms([{'before':'A','after':'B','confirmed':True},{'before':'B','after':'C','confirmed':True}])
        spec=importlib.util.spec_from_file_location('studio_shared',core.REPO/'shared/studio_shared.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with patch.dict(os.environ,{'OWTICS_SHARED_TERMS':str(core.DATA/'terms.json')}):self.assertEqual(m.correct('A B'),'B C')
        with self.assertRaises(ValueError):core.save_terms([{'before':'A','after':'B','confirmed':False}])
    def test_http_origin_token_and_media_range(self):
        server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        base='http://127.0.0.1:'+str(server.server_port)
        self.assertIn('통합 작업실',urllib.request.urlopen(base).read().decode())
        req=urllib.request.Request(base+'/api/register',data=json.dumps({'path':str(self.src)}).encode(),headers={'Content-Type':'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
        self.assertEqual(e.exception.code,403)
        req=urllib.request.Request(base+'/media/'+self.aid,headers={'Range':'bytes=0-3'})
        with urllib.request.urlopen(req) as r:self.assertEqual(r.status,206);self.assertEqual(r.read(),b'fixt')
        with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(base+'/media/../../.git/config')
    def test_local_dictionary_overrides_shared(self):
        core.save_terms([{'before':'wrong','after':'shared','confirmed':True}]);local=self.root/'terms.txt';local.write_text('wrong -> local\n',encoding='utf-8')
        folder=core.REPO/'apps/ow-autocut';sys.path.insert(0,str(folder));self.addCleanup(lambda:sys.path.remove(str(folder)))
        spec=importlib.util.spec_from_file_location('test_app_terms',folder/'user_terms.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        with patch.dict(os.environ,{'OWTICS_SHARED_TERMS':str(core.DATA/'terms.json')}):self.assertEqual(m.read_file(local)[0]['wrong'],'local')
    def test_source_database_is_read_only(self):
        p=self.root/'apps/short-studio/data/studio.sqlite3';p.parent.mkdir(parents=True)
        c=sqlite3.connect(p);c.execute('CREATE TABLE clips(id INTEGER,title TEXT,state TEXT,rev INTEGER)');c.execute("INSERT INTO clips VALUES(1,'clip','queue',2)");c.commit();c.close();before=core.digest(p)
        with patch.object(core,'REPO',self.root),patch.object(Path,'home',return_value=self.root):self.assertEqual(core.jobs()['items'][0]['rev'],2)
        self.assertEqual(before,core.digest(p))
if __name__=='__main__':unittest.main()
