"""Assemble pre-cut recordings on one frame timeline and subtitle only the owner's voice."""
from dataclasses import asdict
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

import core
from core import build_captions, merge, save_json, split_captions_to_fit, write_ass, write_srt, write_xml
from media import binary, choose_video_encoder, encoder_args, probe, run
from pipeline import write_proofread_queue, write_report
from .progress import Progress, run_timed


def ffmpeg(args, stop, log, stage, duration):
    return run_timed([binary('ffmpeg'), '-nostdin', '-v', 'error', '-y', *args],
                     stop, None, log, stage, duration)


def video_info(path, stop):
    data = run([binary('ffprobe'), '-v', 'error', '-select_streams', 'V:0', '-show_streams',
                '-show_data_hash', 'sha256', '-of', 'json', path], stop)
    return json.loads(data)['streams'][0]


def copy_signature(stream):
    keys = ('codec_name', 'codec_tag_string', 'profile', 'width', 'height', 'pix_fmt',
            'sample_aspect_ratio', 'field_order', 'color_range', 'color_space', 'color_transfer',
            'color_primaries', 'extradata_hash', 'side_data_list')
    return [stream.get(key) for key in keys]


def aligned_audio(source, meta, track, samples, rate, channels, filename, stop, log, stage):
    stream = meta['audios'][track]
    offset = float(stream.get('start_time', 0)) - float(meta['video'].get('start_time', 0))
    filters = ['asetpts=PTS-STARTPTS', f'aresample={rate}']
    shift = round(offset * rate)
    if shift > 0:
        filters.append(f'adelay={shift}S:all=1')
    elif shift < 0:
        filters.append(f'atrim=start_sample={-shift}')
    filters += ['apad', f'atrim=end_sample={samples}', 'asetpts=PTS-STARTPTS']
    codec = 'pcm_s16le' if rate == 16000 else 'pcm_s24le'
    ffmpeg(['-i', source, '-map', f'0:a:{track}', '-vn', '-af', ','.join(filters),
            '-ar', str(rate), '-ac', str(channels), '-c:a', codec, '-f', 'w64', filename],
           stop, log, stage, samples / rate)


def concat_input(work, prefix, suffix, count, durations=None):
    lines = ['ffconcat version 1.0']
    for i in range(count):
        lines.append(f"file '{prefix}{i}{suffix}'")
        if durations is not None:
            lines.append(f'duration {durations[i]:.9f}')
    index = work / (prefix + '.ffconcat')
    index.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return ['-f', 'concat', '-safe', '1', '-i', index]


def assemble(paths, output, work, cfg, stop, log, *, normalize=False):
    infos = []
    signatures = []
    for path in paths:
        try:
            meta = probe(path, stop)
            for track in {cfg.audio_track, cfg.mic_track if cfg.mode == 'mic' else cfg.audio_track}:
                if not 0 <= track < len(meta['audios']):
                    raise ValueError(f'오디오 {track + 1}번 트랙이 없습니다.')
            if int(meta['audios'][cfg.audio_track]['channels']) > 2:
                raise ValueError('완성본 오디오는 모노 또는 스테레오 트랙을 선택하세요.')
            if meta['video'].get('color_transfer') in ('smpte2084', 'arib-std-b67') or '10' in meta['video'].get('pix_fmt',''):
                raise ValueError('현재 MP4 출력은 SDR 8비트 녹화를 지원합니다.')
            signatures.append(copy_signature(video_info(path, stop)))
            infos.append(meta)
        except (ValueError, RuntimeError) as exc:
            raise ValueError(f'{path.name} · {exc}') from exc

    first = infos[0]
    # OBS Matroska commonly reports 60/1 or 60000/1001 in r_frame_rate.
    raw_rate = first['video'].get('r_frame_rate')
    target = Fraction(raw_rate if raw_rate and raw_rate != '0/0' else first['fps'])
    if not 1 <= target <= 240:
        target = Fraction(first['fps']).limit_denominator(1001)
    if not 1 <= target <= 240:
        raise ValueError('첫 클립의 프레임 속도를 읽을 수 없습니다.')
    width, height = first['width'], first['height']
    channels = int(first['audios'][cfg.audio_track]['channels'])
    can_copy = (not normalize and first['video']['codec_name'] in ('h264', 'hevc') and signatures[0][-2]
                and all(sig == signatures[0] for sig in signatures)
                and all(abs(float(Fraction(info['fps']) - target)) < .015 for info in infos))
    kind = None
    if not can_copy:
        kind = choose_video_encoder(cfg.video_encoder, stop, log)
        if width % 2 or height % 2:
            width += width % 2
            height += height % 2
    streams = []
    total = 0
    durations = []
    for i, (path, meta) in enumerate(zip(paths, infos)):
        prefix_label = f'클립 {i + 1}/{len(paths)}'
        log(f'클립 {i + 1}/{len(paths)} · {path.name}')
        piece = work / f'v{i}.mp4'
        args = ['-i', path, '-map', f'0:{meta["video"]["index"]}', '-an', '-sn', '-dn']
        if can_copy:
            args += ['-c:v', 'copy']
        else:
            filters = (f'fps={target},scale={width}:{height}:force_original_aspect_ratio=decrease:'
                       f'force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1')
            args += ['-vf', filters, *encoder_args(kind, cfg.crf), '-pix_fmt', 'yuv420p']
        ffmpeg([*args, '-video_track_timescale', str(target.numerator), piece], stop, log,
               prefix_label + ' · 영상 준비', meta['duration'])
        vs = video_info(piece, stop)
        frames = int(vs['nb_frames'])
        if frames < 1:
            raise ValueError(f'{path.name}에 출력 가능한 프레임이 없습니다.')
        # Averages can hide VFR. Normalize a VFR group as a whole rather than
        # joining copied segments with a false boundary or mixing encoder setups.
        if can_copy and abs(float(vs['duration']) * float(target) - frames) > .51:
            return assemble(paths, output, work, cfg, stop, log, normalize=True)
        end = total + frames
        for prefix, rate, count, track in [('a', 48000, channels, cfg.audio_track),
                                          ('m', 16000, 1, cfg.mic_track if cfg.mode == 'mic' else cfg.audio_track)]:
            samples = round(end * rate / target) - round(total * rate / target)
            stage = '완성본 오디오 준비' if prefix == 'a' else '자막용 음성 준비'
            aligned_audio(path, meta, track, samples, rate, count, work / f'{prefix}{i}.w64',
                          stop, log, prefix_label + ' · ' + stage)
        streams.append(dict(path=str(path), start_frame=total, end_frame=end))
        durations.append(float(frames / target))
        total = end

    main = output / 'source_audio.wav'
    analysis = work / 'analysis.wav'
    for prefix, dest in [('a', main), ('m', analysis)]:
        ffmpeg([*concat_input(work, prefix, '.w64', len(paths)), '-c:a', 'copy', '-rf64', 'auto', dest],
               stop, log, '완성본 오디오 연결' if prefix == 'a' else '자막용 음성 연결', float(total / target))
    joined = output / (paths[0].stem[:48] + '_합본.mp4')
    ffmpeg([*concat_input(work, 'v', '.mp4', len(paths), durations), '-i', main,
            '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '320k',
            '-video_track_timescale', str(target.numerator), '-movflags', '+faststart', joined],
           stop, log, '클립 합본 저장', float(total / target))
    video = video_info(joined, stop)
    if int(video['nb_frames']) != total or abs(float(video['duration']) * float(target) - total) > .55:
        raise ValueError('합본의 길이가 클립 프레임 합계와 다릅니다.')
    return joined, analysis, target, total, streams


def prepare(paths, outroot, cfg, stop, log):
    paths = [Path(p).resolve() for p in paths]
    if not paths or any(not p.is_file() for p in paths):
        raise ValueError('녹화가 끝난 클립을 선택하세요.')
    if cfg.mode not in ('reference', 'mic'):
        raise ValueError('등록된 내 목소리 또는 분리 마이크 트랙을 선택하세요.')
    if cfg.mode == 'reference' and not Path(cfg.reference).is_file():
        raise ValueError('등록한 목소리 WAV를 선택하거나 분리 마이크 트랙을 사용하세요.')
    originals = [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    root = Path(outroot).resolve()
    root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='합본_' + time.strftime('%Y%m%d_%H%M%S_'), dir=root))
    with tempfile.TemporaryDirectory(prefix='join_', dir=output) as temp:
        work = Path(temp)
        try:
            with tempfile.TemporaryDirectory(prefix='parts_', dir=work) as parts:
                joined, audio, rate, frames, clips = assemble(paths, output, Path(parts), cfg, stop, log)
                audio = audio.replace(work / 'analysis.wav')
            if originals != [(p.stat().st_size, p.stat().st_mtime_ns) for p in paths]:
                raise ValueError('작업 도중 원본이 변경됐습니다. 녹화가 끝난 뒤 다시 시도하세요.')
            log('합본 완료 · 내 목소리 자막을 생성합니다.')
            caption_project(joined, audio, output, rate, frames, clips, cfg, stop, log)
        except Exception as exc:
            save_json(output / 'error.json', {'error': str(exc)})
            raise
    return output


def caption_project(joined, audio, output, rate, frames, clips, cfg, stop, log):
    from ai import identify, transcribe, vad
    from online import OnlineGlossary
    from user_terms import append_candidates, apply_to_dictionary, ensure_shared_file
    assets = Path(core.__file__).resolve().parent
    dictionary = json.loads((assets / 'dictionary.json').read_text(encoding='utf-8'))
    profile = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'OWAutoCut'
    terms = ensure_shared_file(profile / '고유명사_보정목록.txt')
    apply_to_dictionary(dictionary, terms)
    online = OnlineGlossary(dictionary, cfg, output, stop, log)
    notify = getattr(log, 'progress', lambda sample: None)
    notify(Progress('자막 사전 준비'))
    online.refresh(joined.stem)
    notify(Progress('발화 구간 분석'))
    speech = identify(audio, vad(audio, stop, log), cfg.reference, cfg, stop, log)
    talks = merge([(s['start'], s['end']) for s in speech if s['speaker'] == 'self'], cfg.talk_gap)
    def remember(items):
        apply_to_dictionary(dictionary, terms)
        append_candidates(terms, items, dictionary)
    words, audit, hints, candidates = transcribe(audio, talks, cfg, dictionary, stop, log,
        joined.stem, online, remember) if talks else ([], [], [], [])
    remember(candidates)
    notify(Progress('검수용 자막 저장'))
    save_json(output / 'glossary_used.json', dictionary)
    save_json(output / 'proper_noun_candidates.json', candidates)
    save_json(output / 'glossary_hints.json', hints)
    meta = probe(joined, stop)
    fps = float(rate)
    meta.update(fps=str(rate), duration=float(frames / rate), sample_rate=48000,
                channels=int(meta['audios'][0]['channels']))
    plan = [dict(source_in=0, source_out=frames, start=0, end=frames)]
    dictionary['_source_context'] = joined.stem
    captions = split_captions_to_fit(build_captions(words, plan, fps, dictionary),
                                     meta['width'], meta['height'], cfg.font_size)
    identity = joined.stat()
    save_json(output / 'settings.json', dict(path=str(joined), size=identity.st_size,
              mtime=identity.st_mtime_ns, version=core.VERSION, settings=asdict(cfg)))
    save_json(output / 'timeline.json', dict(meta=meta, clips=plan, recordings=clips, speech=speech,
              talks=talks, tail_padding_frames=0, output_frames=frames))
    save_json(output / 'review.json', audit)
    write_srt(output / 'captions.srt', captions)
    shutil.copyfile(output / 'captions.srt', output / 'captions_draft.srt')
    write_ass(output / 'captions.ass', captions, meta['width'], meta['height'], cfg.font_size)
    shutil.copytree(assets / 'fonts', output / 'fonts', dirs_exist_ok=True)
    write_xml(output / 'premiere.xml', joined, output / 'source_audio.wav', meta, plan)
    items = write_proofread_queue(output, captions, audit, plan, fps,
                                  dictionary.get('_name_harmonizations', []), candidates)
    summary = dict(version=core.VERSION, source=str(joined), workflow='joined_recordings',
                   original_seconds=meta['duration'], kept_seconds=meta['duration'],
                   output_seconds=meta['duration'], removed_seconds=0, padding_seconds=0,
                   clips=len(clips), captions=len(captions), review_items=len(audit),
                   proofread_items=items, warnings=[] if captions else ['자막으로 만들 내 발화를 찾지 못했습니다.'],
                   status='awaiting_proofread')
    save_json(output / 'summary.json', summary)
    write_report(output, summary, audit)

