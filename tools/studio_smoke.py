"""Exercise the usage adapter with real local MP4s, never user projects or uploads."""
import copy,json,shutil,subprocess,tempfile
from pathlib import Path
from unittest.mock import patch
import studio_manifest as adapter

ROOT=Path(__file__).resolve().parents[1]
def run():
    ffmpeg=shutil.which('ffmpeg');probe=shutil.which('ffprobe')
    if not ffmpeg or not probe:raise RuntimeError('ffmpeg와 ffprobe가 필요합니다.')
    qa=ROOT/'local/studio/qa';qa.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=qa) as folder:
        root=Path(folder);source=root/'source.mp4';output=root/'edited.mp4'
        def ff(args):subprocess.run([ffmpeg,'-v','error','-nostdin','-y',*args],check=True,capture_output=True)
        ff(['-f','lavfi','-i','testsrc2=size=160x90:rate=30000/1001','-frames:v','60','-c:v','mpeg4',str(source)])
        ff(['-i',str(source),'-filter_complex','[0:v]split=2[a][b];[a]trim=start_frame=0:end_frame=15,setpts=PTS-STARTPTS[x];[b]trim=start_frame=45:end_frame=60,setpts=PTS-STARTPTS[y];[x][y]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','mpeg4',str(output)])
        metadata=json.loads(subprocess.check_output([probe,'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames,r_frame_rate','-of','json',str(output)]))['streams'][0]
        assert int(metadata['nb_read_frames'])==30,metadata
        assert metadata['r_frame_rate']=='30000/1001',metadata
        plan={'fps':'30000/1001','clips':[{'id':'first','keep':True,'frames':15,'path':str(source),'source_frame':0},{'id':'last','keep':True,'frames':15,'path':str(source),'source_frame':45}]}
        with patch.object(adapter.core,'DATA',root/'catalog'):
            body=adapter.convert(plan,'smoke',1);body.update(output_path=str(output),output_hash=adapter.core.digest(output))
            assert [(p['in_frame'],p['out_frame'])for p in body['placements']]==[(0,15),(15,30)]
            adapter.core.manifest(body,False);assert adapter.core.assets()[0]['works']==0
            adapter.core.manifest(body,True);asset=adapter.core.assets()[0]
            assert (asset['works'],asset['appearances'])==(1,2),asset
            bad=copy.deepcopy(body);bad['revision']=2;bad['output_hash']='0'*64
            try:adapter.core.manifest(bad,True)
            except ValueError:pass
            else:raise AssertionError('stale output accepted')
        print('실제 MP4 30프레임·30000/1001 fps, 2구간 매핑, 확정 집계·변경본 거부 통과. Premiere 출력 검사는 아닙니다.')
if __name__=='__main__':run()
