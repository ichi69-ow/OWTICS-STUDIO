import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tempfile
import unittest
import xml.etree.ElementTree as ET
from core import *

class TimelineTests(unittest.TestCase):
    def test_protect_talk_inside_break(self):
        cfg=Settings(min_break=10,boundary_pad=5,talk_pad=2)
        samples=[dict(start=0,end=120,game=.1,other=.1,**{'break':.3})]
        speech=[dict(start=50,end=70,speaker='self')]
        plan=make_plan(120,30,samples,speech,cfg)
        self.assertEqual([(p['source_in']/30,p['source_out']/30) for p in plan],[(0,5),(48,72),(115,120)])
    def test_unknown_screen_and_voice_preserved(self):
        cfg=Settings(min_break=10,boundary_pad=5)
        for screen in [dict(start=0,end=100,game=.2,other=.2,**{'break':.21}),dict(start=0,end=100,game=.1,other=.1,**{'break':.3})]:
            speech=[dict(start=0,end=100,speaker='unknown')]
            p=make_plan(100,30,[screen],speech,cfg)
            self.assertEqual(p[0]['source_out'],3000)
    def test_speech_does_not_remove_game(self):
        samples=[dict(start=0,end=100,game=.4,other=.1,**{'break':.1})]
        p=make_plan(100,60,samples,[],Settings())
        self.assertEqual(p,[dict(source_in=0,source_out=6000,start=0,end=6000)])
    def test_overlap_subtraction(self):
        self.assertEqual(subtract([[0,100]],[[10,20],[15,30],[90,110]]),[[0,10.0],[30.0,90.0]])
    def test_remap_ntsc(self):
        fps=30000/1001
        plan=[dict(source_in=0,source_out=300,start=0,end=300),dict(source_in=600,source_out=900,start=300,end=600)]
        result=remap(650/fps,700/fps,plan,fps)
        self.assertAlmostEqual(result[0][0],350/fps)
        self.assertAlmostEqual(result[0][1],400/fps)
    def test_caption_cannot_span_deleted_gap(self):
        plan=[dict(source_in=0,source_out=60,start=0,end=60),dict(source_in=150,source_out=240,start=60,end=150)]
        captions=build_captions([dict(start=5.2,end=6,word='아이치입니다.')],plan,30,{})
        self.assertAlmostEqual(captions[0]['start'],2.2)
        self.assertAlmostEqual(captions[0]['end'],3)
    def test_long_talk_excludes_other_and_sparse(self):
        cfg=Settings(long_talk=12)
        speech=[dict(start=0,end=20,speaker='other'),dict(start=30,end=46,speaker='self')]
        self.assertEqual(long_talks(speech,cfg),[[30.,46.]])
    def test_dictionary_only_explicit(self):
        self.assertEqual(clean_text(' 프로퍼  캐스터 ',{}),'프로퍼 캐스터')
        self.assertEqual(clean_text('아 이치',{'아 이치':'아이치'}),'아이치')
    def test_xml_unicode_ntsc_and_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); meta=dict(fps='30000/1001',width=1920,height=1080,duration=100,channels=2,sample_rate=48000)
            plan=[dict(source_in=10,source_out=310,start=0,end=300)]
            write_xml(p/'test.xml',p/'아이치 & 경기.mp4',p/'audio.wav',meta,plan)
            tree=ET.parse(p/'test.xml'); seq=tree.find('sequence')
            self.assertEqual(seq.findtext('rate/ntsc'),'TRUE')
            self.assertEqual(seq.findtext('rate/timebase'),'30')
            clips=seq.findall('.//clipitem'); self.assertEqual(len(clips),3)
            self.assertEqual([c.findtext('in') for c in clips],['10']*3)
            self.assertEqual([c.findtext('sourcetrack/trackindex') for c in clips],['1','1','2'])
            for c in clips:self.assertEqual(len(c.findall('link')),3)
            self.assertEqual([t.findtext('outputchannelindex') for t in seq.findall('media/audio/track')],['1','2'])

if __name__=='__main__':unittest.main()
