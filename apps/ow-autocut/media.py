import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from fractions import Fraction

class Cancelled(Exception): pass

def binary(name):
    found=shutil.which(name)
    if found: return found
    local=Path(__file__).parent/'tools'/f'{name}.exe'
    if local.exists(): return str(local)
    # WinGet links are not always visible until the next sign-in.
    winget=Path(os.environ.get('LOCALAPPDATA',''))/'Microsoft'/'WinGet'
    candidates=list((winget/'Links').glob(name+'.exe'))+list((winget/'Packages').glob('Gyan.FFmpeg*/**/'+name+'.exe'))
    if candidates: return str(candidates[0])
    raise RuntimeError(f'{name} 실행 파일을 찾지 못했습니다. Install.cmd를 실행해 주세요.')

def run(args,stop=None,cwd=None):
    with tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as out:
        p=subprocess.Popen([str(x) for x in args],stdout=out,stderr=err,cwd=cwd,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            while p.poll() is None:
                if stop and stop.is_set(): raise Cancelled('사용자가 중단했습니다.')
                time.sleep(.15)
            out.seek(0); err.seek(0)
            data=out.read()
            if p.returncode:
                raise RuntimeError(err.read().decode('utf-8',errors='replace')[-6000:])
            return data
        finally:
            if p.poll() is None: p.kill(); p.wait()

def probe(path,stop=None):
    raw=json.loads(run([binary('ffprobe'),'-v','error','-show_format','-show_streams','-of','json',path],stop))
    videos=[s for s in raw['streams'] if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')]
    if not videos: raise ValueError('영상 트랙이 없는 파일입니다.')
    v=videos[0]; audios=[s for s in raw['streams'] if s['codec_type']=='audio']
    if not audios: raise ValueError('오디오 트랙이 없습니다.')
    duration=float(raw['format'].get('duration',v.get('duration',0)))
    fps=v.get('avg_frame_rate','0/0')
    if fps=='0/0': fps=v.get('r_frame_rate','0/0')
    if duration<=0 or fps=='0/0': raise ValueError('영상 길이 또는 프레임 속도를 읽지 못했습니다.')
    return dict(duration=duration,fps=fps,width=v['width'],height=v['height'],video=v,audios=audios)

def extract_audio(source,target,track,analysis=True,stop=None):
    meta=probe(source,stop)
    stream=meta['audios'][track]
    offset=float(stream.get('start_time',0))-float(meta['video'].get('start_time',0))
    args=[binary('ffmpeg'),'-nostdin','-v','error','-y','-i',source,'-map',f'0:a:{track}','-vn']
    # Align audio sample zero with video zero, including delayed OBS streams.
    if offset>.0001: args+=['-af',f'adelay={offset*1000:.3f}:all=1']
    elif offset<-.0001: args+=['-af',f'atrim=start={-offset:.9f},asetpts=PTS-STARTPTS']
    args+=['-ac','1','-ar','16000','-c:a','pcm_s16le'] if analysis else ['-c:a','pcm_s24le','-rf64','auto']
    run(args+[target],stop)

def frame_stream(source,step,stop):
    # Stream only sampled, low-resolution analysis frames. Source is untouched.
    args=[binary('ffmpeg'),'-nostdin','-v','error','-i',str(source),'-an','-vf',
          f'fps=1/{step},scale=384:216:force_original_aspect_ratio=decrease,pad=384:216:(ow-iw)/2:(oh-ih)/2',
          '-pix_fmt','rgb24','-f','rawvideo','pipe:1']
    with tempfile.TemporaryFile() as err:
        p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=err,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            index=0; frame_bytes=384*216*3
            while True:
                if stop.is_set(): raise Cancelled()
                # BufferedReader.read fills the requested byte count or reaches EOF.
                data=p.stdout.read(frame_bytes)
                if not data: break
                if len(data)!=frame_bytes: raise RuntimeError('분석 프레임이 손상되었습니다.')
                yield index,data
                index+=1
            p.wait()
            if p.returncode:
                err.seek(0); raise RuntimeError(err.read().decode('utf-8',errors='replace')[-3000:])
        finally:
            p.stdout.close()
            if p.poll() is None: p.kill(); p.wait()

VIDEO_ENCODERS={
    'nvenc':('NVIDIA NVENC','h264_nvenc'),
    'amf':('AMD AMF','h264_amf'),
    'qsv':('Intel Quick Sync','h264_qsv'),
}


def video_encoder_diagnostic(kind,stop=None):
    """Run a tiny real encode to verify an encoder and, for GPU modes, its driver."""
    if kind not in (*VIDEO_ENCODERS,'cpu'):raise ValueError(f'지원하지 않는 영상 인코더: {kind}')
    pixel_filter='format=nv12' if kind in VIDEO_ENCODERS else 'format=yuv420p'
    try:
        run([binary('ffmpeg'),'-nostdin','-v','error','-f','lavfi','-i',
             'color=s=256x256:r=30:d=0.1','-frames:v','1','-vf',pixel_filter,
             *encoder_args(kind,26),'-pix_fmt','yuv420p','-f','null','-'],stop)
        return None
    except Cancelled:raise
    except (RuntimeError,OSError) as exc:return str(exc).strip()


def video_encoder_diagnostics(stop=None):
    checks={kind:video_encoder_diagnostic(kind,stop) for kind in VIDEO_ENCODERS}
    checks['cpu']=video_encoder_diagnostic('cpu',stop)
    return checks


def choose_video_encoder(requested='auto',stop=None,log=lambda s:None):
    """Prefer a working GPU encoder; clearly report CPU fallback when needed."""
    if requested=='cpu':
        log('사용자가 CPU 인코딩을 선택했습니다. 하드웨어 인코더 시험을 건너뜁니다.')
        return 'cpu'
    order=list(VIDEO_ENCODERS)
    if requested in VIDEO_ENCODERS:order=[requested]+[item for item in order if item!=requested]
    failures=[]
    for kind in order:
        label=VIDEO_ENCODERS[kind][0]
        reason=video_encoder_diagnostic(kind,stop)
        if reason is None:
            log(f'사용 가능한 출력 장치: {label} ({VIDEO_ENCODERS[kind][1]})')
            return kind
        detail='\n'.join(line.strip() for line in reason.splitlines()[-4:]) if reason else '사용 불가'
        failures.append(f'{label}: {detail}')
        log(f'{label} 인코딩 사용 불가: {failures[-1]}')
    cpu_reason=video_encoder_diagnostic('cpu',stop)
    if cpu_reason is not None:
        raise RuntimeError('NVIDIA/AMD/Intel GPU 인코더와 CPU x264를 모두 시작하지 못했습니다.\n'+'\n'.join(failures)+'\nCPU x264: '+cpu_reason)
    log('NVENC/AMF/Quick Sync를 사용할 수 없어 CPU x264로 진행합니다. 하드웨어 인코더 원인: '+' | '.join(failures))
    return 'cpu'


def encoder_args(kind,quality):
    if kind=='nvenc':
        return ['-c:v','h264_nvenc','-preset','p6','-tune','hq','-rc','vbr',
                '-cq',str(quality),'-b:v','0']
    if kind=='amf':
        return ['-c:v','h264_amf','-quality','quality','-rc','cqp',
                '-qp_i',str(quality),'-qp_p',str(quality)]
    if kind=='qsv':
        return ['-c:v','h264_qsv','-preset','medium','-global_quality',str(quality)]
    return ['-c:v','libx264','-preset','medium','-crf',str(quality)]


def render(source,main_audio,outdir,meta,plan,rows,cfg,stop,log,tail_padding_frames=0):
    kind=choose_video_encoder(cfg.video_encoder,stop,log)
    return _render(source,main_audio,outdir,meta,plan,rows,cfg,stop,log,kind,tail_padding_frames)

def _render(source,main_audio,outdir,meta,plan,rows,cfg,stop,log,kind,tail_padding_frames=0):
    from core import write_ass
    from owac_join_47b900fb55d2c916.progress import Progress, run_timed
    total_seconds = (plan[-1]['end'] + tail_padding_frames) / float(Fraction(meta['fps']))
    fps=float(Fraction(meta['fps'])); work=Path(outdir)/'render_cache'; work.mkdir(exist_ok=True)
    parts=[]
    shutil.copytree(Path(__file__).parent/'fonts',work/'fonts',dirs_exist_ok=True)
    try:
        for i,p in enumerate(plan):
            if stop.is_set(): raise Cancelled()
            log(f'MP4 출력 {i+1}/{len(plan)} — {kind}, 품질 {cfg.crf} (CQ/CRF)')
            a=p['source_in']/fps; b=p['source_out']/fps; length=(p['end']-p['start'])/fps
            offset=p['start']/fps
            local=[dict(start=max(0,r['start']-offset),end=min(length,r['end']-offset),text=r['text'])
                   for r in rows if r['end']>offset and r['start']<offset+length]
            ass=work/f'part_{i:05}.ass'; part=work/f'part_{i:05}.mp4'
            write_ass(ass,local,meta['width'],meta['height'],cfg.font_size)
            # Seek on each input is accurate when transcoding. Audio is taken from
            # the exact PCM source also used by the Premiere timeline.
            filters=f'fps={meta["fps"]}'
            if local: filters+=f',ass={ass.name}:fontsdir=fonts'
            if kind in VIDEO_ENCODERS:filters+=',format=nv12'
            args=[binary('ffmpeg'),'-nostdin','-v','error','-y','-ss',f'{a:.9f}','-i',source,
                  '-ss',f'{a:.9f}','-i',main_audio,'-t',f'{length:.9f}','-map','0:v:0','-map','1:a:0',
                  '-vf',filters,*encoder_args(kind,cfg.crf),'-pix_fmt','yuv420p',
                  '-c:a','alac','-af',f'apad,atrim=duration={length:.9f}',
                  '-video_track_timescale','90000',str(part.resolve())]
            run_timed(args,stop,work,log,'자막 렌더링',total_seconds,offset,length)
            parts.append(part)
        if tail_padding_frames:
            pad_seconds=tail_padding_frames/fps
            pad=work/'tail_padding.mp4'
            layout='mono' if meta['channels']==1 else 'stereo'
            log(f'길이 보호용 검은 화면·무음 생성 — {pad_seconds/60:.1f}분, {kind}')
            args=[binary('ffmpeg'),'-nostdin','-v','error','-y','-f','lavfi','-i',
                  f'color=c=black:s={meta["width"]}x{meta["height"]}:r={meta["fps"]}:d={pad_seconds:.9f}',
                  '-f','lavfi','-i',f'anullsrc=channel_layout={layout}:sample_rate={meta["sample_rate"]}',
                  '-t',f'{pad_seconds:.9f}','-map','0:v:0','-map','1:a:0','-vf',f'fps={meta["fps"]}',
                  *encoder_args(kind,cfg.crf),'-pix_fmt','yuv420p','-ac',str(meta['channels']),
                  '-c:a','alac','-af',f'apad,atrim=duration={pad_seconds:.9f}',
                  '-video_track_timescale','90000',str(pad.resolve())]
            run_timed(args,stop,work,log,'끝 구간 렌더링',total_seconds,total_seconds-pad_seconds,pad_seconds)
            parts.append(pad)
        listing=work/'parts.txt'
        listing.write_text(''.join(f"file '{p.name}'\n" for p in parts),encoding='utf-8')
        target=Path(outdir)/'edited.mp4'; pending=Path(outdir)/'edited.pending.mp4'
        # Lossless temporary audio prevents AAC encoder-delay accumulating at cuts.
        run_timed([binary('ffmpeg'),'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',listing.name,
             '-c:v','copy','-c:a','aac','-b:a','320k','-movflags','+faststart',str(pending.resolve())],stop,work,log,'최종 MP4 저장',total_seconds)
        if hasattr(log,'progress'): log.progress(Progress('출력 길이 확인'))
        actual=probe(pending,stop); expected=(plan[-1]['end']+tail_padding_frames)/fps
        if abs(actual['duration']-expected)>max(.15,2/fps):
            raise RuntimeError(f'출력 길이 검증 실패: 예상 {expected:.3f}s / 실제 {actual["duration"]:.3f}s')
        pending.replace(target)
        from core import save_json
        metric={'nvenc':'CQ','amf':'QP','qsv':'global_quality','cpu':'CRF'}[kind]
        save_json(Path(outdir)/'encoder.json',{'encoder':kind,'quality':cfg.crf,'metric':metric})
    finally:
        # User source/output never removed; only our uniquely named render cache.
        shutil.rmtree(work,ignore_errors=True)
