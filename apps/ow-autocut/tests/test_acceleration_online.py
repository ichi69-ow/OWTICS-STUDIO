import sys,json,tempfile,threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Settings
from glossary import bounded_prompt,select_terms
from hardware import with_device_retry
from online import OnlineGlossary,unknown_candidates,SafeRedirect

class AccelerationAndSearchTests(TestCase):
    def test_gpu_failure_retries_cpu_but_other_errors_do_not(self):
        calls=[]
        def fn(device):
            calls.append(device)
            if device=='cuda':raise RuntimeError('CUDA out of memory')
            return 'done'
        with patch('hardware.choose_device',return_value='cuda'),patch('hardware.release_gpu'):
            self.assertEqual(with_device_retry(fn,'auto',lambda _:None,'test'),'done')
            self.assertEqual(calls,['cuda','cpu'])
            with self.assertRaises(ValueError):with_device_retry(Mock(side_effect=ValueError('bad file')),'auto',lambda _:None,'test')
            with self.assertRaises(RuntimeError):with_device_retry(fn,'cuda',lambda _:None,'test')

    def test_tokenizer_encoding_and_relevant_terms(self):
        dictionary={'entries':[{'canonical':'트레이서'},{'canonical':'젠야타'}]}
        terms=select_terms(dictionary,'젠야타가 왔다')
        self.assertEqual(terms[0],'젠야타')
        tokenizer=NS(encode=lambda s:NS(ids=list(s)))
        prompt,used=bounded_prompt(terms,tokenizer,max_tokens=30)
        self.assertLessEqual(len(prompt),30)
        self.assertIn('젠야타',used)

    def test_search_dedup_budget_and_fresh_job(self):
        with tempfile.TemporaryDirectory() as root,patch('online.search_key',return_value='test-key'),patch.dict('os.environ',{'LOCALAPPDATA':root}):
            stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
            cfg=Settings(search_budget=1)
            result=json.dumps({'web':{'results':[
                {'title':'NewPlayer - Liquipedia Overwatch Wiki','url':'https://liquipedia.net/overwatch/NewPlayer','description':'Overwatch player'},
                {'title':'Wrong','url':'https://evil.example/overwatch','description':'Overwatch player'}]}})
            with patch('online.fetch',return_value=result) as fetch:
                obj=OnlineGlossary({'entries':[]},cfg,root,stop,lambda _:None)
                self.assertEqual(obj.lookup('뉴플레이어'),['NewPlayer'])
                self.assertEqual(obj.lookup('뉴플레이어'),[])
                obj.lookup('다른선수')
                self.assertEqual(fetch.call_count,1)
                self.assertTrue(any(r['status']=='budget_reached' for r in obj.records))
                self.assertEqual(obj.dictionary['entries'][0]['source_type'],'search_candidate')
                newjob=OnlineGlossary({'entries':[]},cfg,root,stop,lambda _:None)
                newjob.lookup('뉴플레이어')
                self.assertEqual(fetch.call_count,2)

    def test_no_key_and_network_failure_continue(self):
        with tempfile.TemporaryDirectory() as root,patch('online.search_key',return_value=''),patch.dict('os.environ',{'LOCALAPPDATA':root}):
            obj=OnlineGlossary({'entries':[]},Settings(),root,threading.Event(),lambda _:None)
            with patch.object(obj,'public_page',side_effect=OSError('offline')):
                obj.refresh('T1')
            self.assertEqual(obj.lookup('뉴네임'),[])
            self.assertEqual([r['status'] for r in obj.records],['refresh_failed','search_unavailable'])

    def test_unknown_names_and_redirect_guard(self):
        seg=NS(words=[NS(word='뉴네임',probability=.95),NS(word='선수가',probability=.99),NS(word='그런데',probability=.2)])
        self.assertEqual(unknown_candidates([seg],{'entries':[]}),['뉴네임'])
        with self.assertRaises(ValueError):SafeRedirect().redirect_request(NS(full_url='https://namu.wiki/w/test'),None,302,'',{},'https://127.0.0.1/')

    def test_nvenc_failure_restarts_full_render_cpu(self):
        from media import render
        with patch('media.nvenc_available',return_value=True),patch('media._render',side_effect=[RuntimeError('NVENC driver error'),'ok']) as run:
            self.assertEqual(render(None,None,None,None,None,None,Settings(),None,lambda _:None),'ok')
            self.assertEqual([c.args[-1] for c in run.call_args_list],['nvenc','cpu'])
