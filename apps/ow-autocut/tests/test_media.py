import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch
import hashlib
import json
import numpy as np
from core import Settings
from media import run, binary, probe, extract_audio, render

class MediaIntegrationTests(unittest.TestCase):
    def test_real_export_and_source_integrity(self):
        from pipeline import process
        with tempfile.TemporaryDirectory(prefix='ow_test_') as folder:
            root=Path(folder); source=root/'원본 & 공백.mp4'; stop=threading.Event()
            run([binary('ffmpeg'),'-nostdin','-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=30:duration=12',
                 '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=12',
                 '-f','lavfi','-i','sine=frequency=880:sample_rate=48000:duration=12',
                 '-map','0:v','-map','1:a','-map','2:a','-c:v','libx264','-preset','ultrafast','-c:a','aac',source])
            original_hash=hashlib.sha256(source.read_bytes()).hexdigest()
            cfg=Settings(mode='mic',audio_track=1,mic_track=0,render=True,min_break=2,boundary_pad=0,talk_pad=0,long_talk=1,device='cpu',video_encoder='cpu',online_lookup=False)
            samples=[dict(start=0,end=3,game=.4,other=.1,**{'break':.1}),
                     dict(start=3,end=8,game=.1,other=.1,**{'break':.4}),
                     dict(start=8,end=12,game=.4,other=.1,**{'break':.1})]
            speech=[dict(start=8,end=11,speaker='self',score=None)]
            words=[dict(start=8.2,end=9.5,word='아이치 테스트입니다.',probability=.95)]
            with patch('ai.screens',return_value=samples),patch('ai.vad',return_value=[[8,11]]),patch('ai.identify',return_value=speech),patch('ai.transcribe',return_value=(words,[])):
                output=process(source,root/'output',cfg,stop,lambda x:None)
            self.assertEqual(original_hash,hashlib.sha256(source.read_bytes()).hexdigest())
            result=probe(output/'edited.mp4');self.assertAlmostEqual(result['duration'],7,delta=.12)
            self.assertEqual((result['width'],result['height']),(320,180))
            self.assertEqual(len(result['audios']),1)
            summary=json.loads((output/'summary.json').read_text())
            self.assertEqual(summary['status'],'complete');self.assertEqual(summary['captions'],1)
            self.assertIn('00:00:03,200',(output/'captions.srt').read_text(encoding='utf-8-sig'))
            tree=ET.parse(output/'premiere.xml');self.assertEqual(tree.findtext('sequence/duration'),'210')
            raw=run([binary('ffmpeg'),'-v','error','-i',output/'edited.mp4','-t','1','-ac','1','-ar','16000','-f','f32le','pipe:1'])
            data=np.frombuffer(raw,dtype='<f4'); peak=np.argmax(abs(np.fft.rfft(data)));hz=peak*16000/len(data)
            self.assertAlmostEqual(hz,880,delta=3) # main audio selection is respected
            self.assertFalse((output/'render_cache').exists())

if __name__=='__main__':unittest.main()
