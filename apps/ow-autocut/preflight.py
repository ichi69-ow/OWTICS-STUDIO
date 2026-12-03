"""Fast checks before a long video job starts, including a temporary output write check."""
from fractions import Fraction
import shutil
import tempfile
import re
from pathlib import Path

from media import binary, probe, run, video_encoder_diagnostics, VIDEO_ENCODERS, Cancelled

GIB=1024**3

def check_job(source,outroot,cfg,log=lambda text:None,stop=None):
    """Return actionable checks without starting a job; only a temporary output probe is created."""
    source=Path(source).resolve();outroot=Path(outroot).resolve()
    if stop and stop.is_set():raise Cancelled()
    errors=[];warnings=[];checks=[]
    def add(label,ok,detail,warning=False):
        checks.append({'label':label,'ok':bool(ok),'detail':str(detail),'warning':warning})
        if not ok and not warning:errors.append(f'{label}: {detail}')
        elif not ok:warnings.append(f'{label}: {detail}')
        log(f'{"확인" if ok else "주의"}: {label} — {detail}')

    add('원본 영상',source.is_file(),source.name if source.is_file() else '파일을 찾을 수 없습니다.')
    if not source.is_file():return {'checks':checks,'errors':errors,'warnings':warnings}
    try:
        ffmpeg=binary('ffmpeg');binary('ffprobe')
        add('FFmpeg 도구',True,f'ffmpeg / ffprobe 준비됨')
    except (OSError,RuntimeError) as exc:
        add('FFmpeg 도구',False,str(exc))
        return {'checks':checks,'errors':errors,'warnings':warnings}
    try:
        filters=run([ffmpeg,'-hide_banner','-filters'],stop).decode('utf-8',errors='replace')
        has_ass=bool(re.search(r'\bass\b',filters))
        add('자막 렌더 기능',has_ass or not cfg.render,'FFmpeg libass 필터 사용 가능' if has_ass else 'libass 필터가 없습니다. MP4 렌더링을 켜려면 FFmpeg 구성을 확인하세요.',warning=not cfg.render and not has_ass)
    except Cancelled:raise
    except Exception as exc:add('자막 렌더 기능',False,str(exc))
    try:meta=probe(source,stop)
    except Cancelled:raise
    except Exception as exc:
        add('영상 읽기',False,str(exc))
        return {'checks':checks,'errors':errors,'warnings':warnings}
    duration=float(meta['duration']);size=source.stat().st_size
    add('영상 정보',True,f'{duration/60:.1f}분 · {meta["width"]}×{meta["height"]} · {size/GIB:.2f}GB')
    if cfg.audio_track>=len(meta['audios']):
        add('오디오 트랙',False,f'선택한 트랙 {cfg.audio_track+1}이 없습니다. 총 {len(meta["audios"])}개입니다.')
    elif cfg.mode=='mic' and cfg.mic_track>=len(meta['audios']):
        add('마이크 트랙',False,f'선택한 트랙 {cfg.mic_track+1}이 없습니다. 총 {len(meta["audios"])}개입니다.')
    else:
        add('오디오 트랙',True,f'완성본 {cfg.audio_track+1}번'+(f' · 마이크 {cfg.mic_track+1}번' if cfg.mode=='mic' else ''))
    if cfg.mode=='reference' and not Path(cfg.reference).is_file():
        add('목소리 등록',False,'아이치 목소리 샘플이 없습니다. 먼저 5~60초 음성을 등록하세요.')
    elif cfg.mode=='reference':add('목소리 등록',True,'등록 파일을 찾았습니다.')

    fps=Fraction(meta['fps']);rate=float(fps)
    fixed=abs(rate-round(rate))<.0001 or abs(rate-round(rate)*1000/1001)<.0001
    if not fixed:add('프레임 속도',False,f'지원 목록과 맞지 않는 {meta["fps"]}입니다.')
    else:add('프레임 속도',True,f'{rate:.3f}fps')
    video_rate=meta['video'].get('r_frame_rate','0/0')
    if video_rate!='0/0' and abs(float(Fraction(video_rate))-rate)>.05:
        add('프레임 유형',False,'가변 프레임으로 추정됩니다. CFR 원본을 사용하세요.')
    selected=meta['audios'][min(cfg.audio_track,len(meta['audios'])-1)]
    channels=int(selected.get('channels',2));sample_rate=int(selected.get('sample_rate',48000))
    if channels>2:add('오디오 형식',False,'현재 출력은 모노/스테레오만 지원합니다.')
    pcm_bytes=int(duration*sample_rate*channels*3*1.3)
    required=max(2*GIB,pcm_bytes)
    disk_root=outroot
    while not disk_root.exists() and disk_root!=disk_root.parent:disk_root=disk_root.parent
    try:
        free=shutil.disk_usage(disk_root).free
        detail=f'필요 최소 약 {required/GIB:.1f}GB · 현재 여유 {free/GIB:.1f}GB'
        add('출력 디스크 공간',free>=required,detail)
    except OSError as exc:add('출력 디스크 공간',False,str(exc))
    if cfg.render and (meta['video'].get('color_transfer') in ('smpte2084','arib-std-b67') or '10' in meta['video'].get('pix_fmt','')):
        add('영상 색상 형식',False,'HDR/10비트 원본은 MP4 렌더링을 끄고 XML로 작업하세요.')
    else:add('영상 색상 형식',True,'현재 설정에서 처리할 수 있습니다.')

    model_dir=Path.home()/'.cache'/'huggingface'/'hub'/f'models--Systran--faster-whisper-{cfg.model}'
    local_model=any((model_dir/'snapshots').glob('*')) if (model_dir/'snapshots').is_dir() else False
    add('음성 모델',local_model,'로컬 캐시를 찾았습니다.' if local_model else '첫 실행이면 모델 다운로드가 필요할 수 있습니다.',warning=not local_model)
    try:
        from hardware import diagnostics
        hardware={'device':'cpu','messages':['사용자가 CPU 처리를 선택했습니다.']} if cfg.device=='cpu' else diagnostics()
        device=hardware.get('device','cpu')
        device_detail='NVIDIA CUDA 사용 가능' if device=='cuda' else 'AI는 CPU로 실행됩니다.'
        if hardware.get('whisper_gpu_error'):device_detail+=' · Whisper GPU 확인 실패: '+str(hardware['whisper_gpu_error'])
        add('AI 장치',device=='cuda' or cfg.device!='cuda',device_detail+(' · '+'; '.join(hardware.get('messages',[])) if hardware.get('messages') else ''),warning=device!='cuda' and cfg.device!='cuda')
    except Exception as exc:
        add('AI 장치',cfg.device!='cuda',f'상태 확인 실패: {exc}',warning=cfg.device!='cuda')
    encoder_result=None
    if cfg.render:
        try:
            encoder_result=video_encoder_diagnostics(stop)
            selected_encoder=next((kind for kind,error in encoder_result.items() if error is None),None)
            if selected_encoder in VIDEO_ENCODERS:
                detail=f'{VIDEO_ENCODERS[selected_encoder][0]} 사용 가능'
                add('영상 인코더',True,detail)
            elif selected_encoder=='cpu':
                failures='; '.join(f'{kind}: {error.splitlines()[-1] if error else ""}' for kind,error in encoder_result.items() if kind in VIDEO_ENCODERS and error)
                add('영상 인코더',False,'하드웨어 인코더를 찾지 못해 CPU x264 사용 예정'+(f' · {failures}' if failures else ''),warning=True)
            else:
                failures='; '.join(str(e).splitlines()[-1] for e in encoder_result.values() if e)
                add('영상 인코더',False,'GPU와 CPU 인코더를 모두 사용할 수 없습니다. '+failures)
        except Cancelled:raise
        except Exception as exc:add('영상 인코더',False,f'장치 시험 실패: {exc}')
    try:
        outroot.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix='.owautocut_preflight_',dir=outroot,delete=True):pass
        add('결과 폴더',True,f'{outroot} · 쓰기 가능')
    except OSError as exc:add('결과 폴더',False,str(exc))
    return {'checks':checks,'errors':errors,'warnings':warnings,'source':str(source),'output':str(outroot),
            'duration':duration,'model':cfg.model,'ai_device':device if 'device' in locals() else 'unknown',
            'encoders':encoder_result}
