import copy
import hashlib
import tempfile
import unittest
from pathlib import Path
from reference import SOURCE,Midseason
from engine import from_reference,profile_info,split,preview_window,kept,save,load,srt,validate


class MidseasonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=Midseason();cls.pid=cls.ref.main[0]['id'];cls.plan=from_reference(cls.ref,cls.pid,0,5)

    def test_only_midseason_profiles(self):
        self.assertEqual([s['name'] for s in self.ref.main],['패치','볼징징','추가가이'])
        self.assertEqual(len(self.ref.sequences),10)
        self.assertEqual(self.ref.snapshot()['source'],str(SOURCE))

    def test_real_caption_and_font_evidence(self):
        info=profile_info(self.ref,self.pid)
        self.assertEqual(info['v1_count'],184)
        self.assertAlmostEqual(info['v1_median'],3.0083333333333333)
        self.assertIn('NanumGothicBold',[f[0] for f in info['font_candidates']])
        self.assertIn('공지를 개밤티로 해서 재공지..',[s for texts in info['captions'].values() for s in texts])

    def test_reference_window_frames_and_caption_boundaries(self):
        self.assertEqual(sum(c['frames'] for c in self.plan['clips']),300)
        self.assertTrue(any(c['caption'] for c in self.plan['clips']))
        self.assertTrue(all(c['frames']>0 for c in self.plan['clips']))
        self.assertEqual(self.plan['reference_sha256'],self.ref.digest)

    def test_split_preserves_source_frame(self):
        p=split(self.plan,60)
        self.assertEqual(p['clips'][0]['frames'],60)
        self.assertEqual(p['clips'][1]['source_frame'],p['clips'][0]['source_frame']+60)
        self.assertEqual(sum(c['frames'] for c in p['clips']),300)

    def test_ripple_and_srt(self):
        p=split(self.plan,60);p['clips'][0]['keep']=False;p['clips'][1]['caption']='타이밍 테스트'
        self.assertEqual(kept(p)[0]['output_frame'],0)
        self.assertIn('00:00:00,000',srt(p))
        self.assertIn('타이밍 테스트',srt(p))

    def test_save_restore(self):
        p=copy.deepcopy(self.plan);p['clips'][0]['keep']=False;p['clips'][1]['caption']='새 자막'
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'edit.json';save(out,p,self.ref);restored=load(out,self.ref)
        self.assertEqual(p,restored)

    def test_invalid_or_unrelated_project_rejected(self):
        for key,val in [('reference','other.prproj'),('profile_id','other'),('reference_sha256','wrong'),('caption_y',float('nan'))]:
            p=copy.deepcopy(self.plan);p[key]=val
            with self.assertRaises(ValueError):validate(p,self.ref)
        p=copy.deepcopy(self.plan);p['clips'][0]['frames']=-1
        with self.assertRaises(ValueError):validate(p,self.ref)

    def test_original_unchanged(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),self.ref.digest)

    def test_preview_window_preserves_source_offset(self):
        p=preview_window(self.plan,100,120)
        self.assertEqual(sum(c['frames'] for c in kept(p)),120)
        self.assertEqual(p['clips'][0]['source_frame'],self.plan['clips'][0]['source_frame']+100)
        self.assertEqual(self.plan['size'],[960,540])

    def test_transcript_boundaries_preserve_source_and_exclusions(self):
        from speech import apply_segments
        p=split(self.plan,60);p['clips'][0]['keep']=False
        first_kept=kept(p)[0]
        q=apply_segments(p,[dict(start=0,end=1,text='새 자막')])
        self.assertFalse(q['clips'][0]['keep'])
        self.assertEqual(kept(q)[0]['source_frame'],first_kept['source_frame'])
        self.assertEqual(kept(q)[0]['frames'],60)
        self.assertEqual(kept(q)[0]['caption'],'새 자막')
        self.assertEqual(sum(c['frames'] for c in kept(q)),240)


if __name__=='__main__':unittest.main()
