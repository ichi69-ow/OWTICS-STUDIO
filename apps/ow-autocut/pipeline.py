from dataclasses import asdict
from fractions import Fraction
import hashlib
import html
import json
import os
import difflib
import re
import secrets
import shutil
import time
from pathlib import Path
from core import (VERSION, Settings, make_plan, long_talks, merge, build_captions, save_json,
                  write_srt, write_xml, write_ass, read_srt, remap, srt_time,
                  normalize_proper_name_endings, split_captions_to_fit)
from media import binary, run, probe, extract_audio, render

def process(source,outroot,cfg,stop,log):
    from ai import screens, vad, identify, transcribe, game_audio_evidence, mixed_audio_evidence
    from online import OnlineGlossary
    source=Path(source).resolve()
    if not source.is_file(): raise ValueError('원본 파일을 찾지 못했습니다.')
    meta=probe(source,stop); fps=float(Fraction(meta['fps']))
    if cfg.audio_track>=len(meta['audios']): raise ValueError('선택한 최종 출력 오디오 트랙이 없습니다.')
    if cfg.mode=='mic' and cfg.mic_track>=len(meta['audios']): raise ValueError('선택한 분리 마이크 트랙이 없습니다.')
    if cfg.mode=='reference' and not Path(cfg.reference).is_file(): raise ValueError('먼저 아이치 목소리를 등록해 주세요.')
    # FCP7 only supports integer/1000:1001 timebases. Never pretend other rates map exactly.
    if not (abs(fps-round(fps))<.0001 or abs(fps-round(fps)*1000/1001)<.0001):
        raise ValueError(f'지원하지 않는 프레임 속도 {meta["fps"]}. CFR 원본을 사용해 주세요.')
    r=meta['video'].get('r_frame_rate','0/0')
    if r!='0/0' and abs(float(Fraction(r))-fps)>.05:
        raise ValueError('가변 프레임 영상으로 추정됩니다. 이 버전은 고정 프레임(CFR) 원본을 지원합니다.')
    selected=meta['audios'][cfg.audio_track]
    meta.update(channels=int(selected['channels']),sample_rate=int(selected['sample_rate']))
    if meta['channels']>2: raise ValueError('현재 버전의 최종 출력 오디오는 모노/스테레오를 지원합니다.')
    if cfg.render and (meta['video'].get('color_transfer') in ('smpte2084','arib-std-b67') or '10' in meta['video'].get('pix_fmt','')):
        raise ValueError('HDR/10bit 원본은 MP4 자동 출력을 끄고 원본 참조 XML로 작업해 주세요.')
    outroot=Path(outroot).resolve(); outroot.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(outroot).free < max(2*1024**3,meta['duration']*meta['sample_rate']*meta['channels']*3*1.3):
        raise ValueError('출력 디스크 여유 공간이 부족합니다. 최소 PCM 오디오와 작업 공간이 필요합니다.')
    stat=source.stat(); identity=dict(path=str(source),size=stat.st_size,mtime=stat.st_mtime_ns,version=VERSION,settings=asdict(cfg))
    if cfg.mode=='reference':
        ref=Path(cfg.reference); identity['reference_hash']=hashlib.sha256(ref.read_bytes()).hexdigest()
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:16]
    cache=outroot/'.analysis_cache'/key; cache.mkdir(parents=True,exist_ok=True)
    output_name=source.stem[:60]+'_'+time.strftime('%Y%m%d_%H%M%S')
    output=outroot/output_name
    suffix=1
    while True:
        try:
            output.mkdir(exist_ok=False)
            break
        except FileExistsError:
            output=outroot/f'{output_name}_{suffix:02d}'
            suffix+=1
    def cached(name,func):
        path=cache/(name+'.json')
        if path.exists():
            log(f'{name}: 완료된 분석 재사용'); return json.loads(path.read_text(encoding='utf-8'))
        value=func(); save_json(path,value); return value
    try:
        log(f'원본: {meta["duration"]/60:.1f}분 / {meta["width"]}×{meta["height"]} / {fps:.3f}fps')
        save_json(output/'settings.json',identity)
        audio=cache/'analysis.wav'
        if not audio.exists():
            log('분석용 오디오 생성 — 원본 변경 없음')
            pending=cache/'analysis.pending.wav'
            extract_audio(source,pending,cfg.mic_track if cfg.mode=='mic' else cfg.audio_track,True,stop)
            pending.replace(audio)
        sample=cached('screens_interview_v1',lambda:screens(source,meta['duration'],cfg,stop,log))
        speech_spans=cached('vad',lambda:vad(audio,stop,log))
        speech=cached('speakers',lambda:identify(audio,speech_spans,cfg.reference,cfg,stop,log))
        if cfg.mode=='mic' and cfg.audio_track!=cfg.mic_track:
            program_audio=cache/'program_analysis.wav'
            if not program_audio.exists():
                log('게임 소리와 개인 마이크 파형 분리 분석')
                pending=cache/'program_analysis.pending.wav'
                extract_audio(source,pending,cfg.audio_track,True,stop)
                pending.replace(program_audio)
            evidence=cached('game_sound',lambda:game_audio_evidence(
                program_audio,audio,meta['duration'],cfg,stop,log))
            for i,row in enumerate(sample):
                if i<len(evidence):row.update(evidence[i])
        elif cfg.mode!='mic':
            evidence=mixed_audio_evidence(audio,sample,speech_spans,stop,log)
            for i,row in enumerate(sample):
                if i<len(evidence):row.update(evidence[i])
        plan=make_plan(meta['duration'],fps,sample,speech,cfg)
        if not plan: raise RuntimeError('남길 구간이 없습니다. 원본을 보호하기 위해 출력을 중단했습니다.')
        retained=plan[-1]['end']/fps
        warnings=[]
        if retained<meta['duration']*.15:
            warnings.append('제거 비율이 85%를 초과해 자동 보호가 작동했습니다. 이번 결과는 원본 전체를 유지합니다.')
            plan=[dict(source_in=0,source_out=int(meta['duration']*fps),start=0,end=int(meta['duration']*fps))]
            retained=plan[-1]['end']/fps
        retained_frames=plan[-1]['end']
        padding_frames=0
        if retained<50*60:
            low=round(55*60*fps); high=round(70*60*fps)
            output_frames=low+secrets.randbelow(high-low+1)
            padding_frames=max(0,output_frames-retained_frames)
            if padding_frames:
                warnings.append(f'결과가 50분 미만이어서 결과 길이 추측을 어렵게 하도록 끝에 검은 화면과 무음 {padding_frames/fps/60:.1f}분을 추가했습니다. 최종 길이 {output_frames/fps/60:.1f}분.')
                log(f'결과 길이 보호: 검은 화면·무음 {padding_frames/fps/60:.1f}분 추가')
        output_frames=retained_frames+padding_frames
        output_duration=output_frames/fps
        talks=long_talks(speech,cfg)
        # Keep the edit-selection threshold separate from subtitle coverage.
        caption_talks=merge([[s["start"],s["end"]] for s in speech if s["speaker"]=="self"],cfg.talk_gap)
        terms_path=Path(__file__).parent/'dictionary.json'
        dictionary=json.loads(terms_path.read_text(encoding='utf-8'))
        from user_terms import apply_to_dictionary, append_candidates, ensure_shared_file
        user_terms_path=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'OWAutoCut'/'고유명사_보정목록.txt'
        user_terms_path=ensure_shared_file(user_terms_path)
        apply_to_dictionary(dictionary,user_terms_path)
        online=OnlineGlossary(dictionary,cfg,output,stop,log)
        online.refresh(source.stem)
        roster_records=[record for record in online.records
                        if record.get('status') in ('roster_page_read','roster_refresh_failed')]
        save_json(output/'team_rosters.json',roster_records)
        # A fresh online run must not silently bypass unknown-name searches via
        # an old transcript checkpoint. Offline mode can reuse deterministic cache.
        textkey=hashlib.sha256(json.dumps(dict(dictionary=dictionary,candidate_filter_version=4),sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:8]
        def persist_candidates(items):
            # If the user is editing the Notepad list during the run, reload
            # confirmed corrections at each speech chunk boundary.
            apply_to_dictionary(dictionary,user_terms_path)
            append_candidates(user_terms_path,items,dictionary)
            log(f'고유명사 후보 메모장 갱신: {len(items)}건')
        if caption_talks:
            action=lambda:transcribe(audio,caption_talks,cfg,dictionary,stop,log,source.stem,online,persist_candidates)
            decoded=action() if cfg.online_lookup else cached('transcript_'+textkey,action)
            words,audit=decoded[:2]
            save_json(output/'glossary_hints.json',decoded[2] if len(decoded)>2 else [])
            candidates=decoded[3] if len(decoded)>3 else []
        else:
            words,audit,candidates=[],[],[]; warnings.append('아이치 음성으로 판별된 발화가 없어 자막을 생성하지 못했습니다.')
        apply_to_dictionary(dictionary,user_terms_path)
        append_candidates(user_terms_path,candidates,dictionary)
        save_json(output/'proper_noun_candidates.json',candidates)
        log(f'고유명사 후보 {len(candidates)}건을 메모장 목록과 결과 폴더에 기록했습니다.')
        save_json(output/'glossary_used.json',dictionary)
        if cfg.online_lookup and not online.key:
            warnings.append('검색 API 키 미설정: 미확인 고유명사 실시간 검색은 실행되지 않았습니다.')
        if cfg.online_lookup and any(r.get('status') in ('search_failed','refresh_failed','budget_reached') for r in online.records):
            warnings.append('일부 온라인 확인 실패 또는 검색 한도 도달. online_sources.json에 출처/실패 기록이 있습니다.')
        dictionary['_source_context']=source.stem
        captions=build_captions(words,plan,fps,dictionary)
        captions=split_captions_to_fit(captions,meta['width'],meta['height'],cfg.font_size)
        dictionary.pop('_source_context',None)
        harmonizations=dictionary.pop('_name_harmonizations',[])
        if harmonizations:
            save_json(output/'name_harmonization.json',harmonizations)
            warnings.append(f'영웅·팀·선수 이름의 유사 표기 {len(harmonizations)}건을 대표 표기로 자동 통일했습니다. 자막 검수에서 확인할 수 있습니다.')
        current=source.stat()
        if (current.st_size,current.st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):
            raise RuntimeError('분석 중 원본 파일이 변경되었습니다. 녹화/복사가 완료된 뒤 다시 실행해 주세요.')
        # Pass 3: timeline, reading speed, duplicate text checks.
        for i,row in enumerate(captions):
            if len(row['text'])/(row['end']-row['start'])>18:
                audit.append(dict(start=row['start'],end=row['end'],reason='편집 타임라인: 자막 읽기 속도 빠름',first=row['text']))
            if i and row['text']==captions[i-1]['text']:
                audit.append(dict(start=row['start'],end=row['end'],reason='편집 타임라인: 반복 자막 확인 필요',first=row['text']))
        unknown=sum(s['end']-s['start'] for s in speech if s['speaker']=='unknown')
        if unknown: warnings.append(f'목소리 판별이 불확실한 발화 {unknown:.1f}초를 삭제하지 않고 보존했습니다. 이 구간은 자막 대상에서 제외했습니다.')
        if cfg.mode=='all': warnings.append('전체 음성 모드: 중계진과 아이치를 구분하지 않습니다. 중계진 발화도 유지/자막 대상입니다.')
        warnings.append('경기/대기 판별과 목소리 점수는 실제 OWCS 영상으로 보정하지 않은 실험적 기준입니다. 오판 가능성이 있습니다.')
        warnings.append('프리미어 XML에는 선택한 최종 출력 오디오 트랙만 포함됩니다. 다른 트랙은 원본에 보존됩니다.')
        save_json(output/'timeline.json',dict(meta=meta,clips=plan,speech=speech,talks=talks,
                    tail_padding_frames=padding_frames,output_frames=output_frames))
        save_json(output/'review.json',audit)
        write_srt(output/'captions.srt',captions)
        shutil.copyfile(output/'captions.srt',output/'captions_draft.srt')
        proofread_items=write_proofread_queue(output,captions,audit,plan,fps,harmonizations,candidates)
        write_ass(output/'captions.ass',captions,meta['width'],meta['height'],cfg.font_size)
        shutil.copytree(Path(__file__).parent/'fonts',output/'fonts',dirs_exist_ok=True)
        log('프리미어용 원본 오디오 준비 — 무압축 PCM, 영상 화질 변경 없음')
        main_audio=output/'source_audio.wav'; extract_audio(source,main_audio,cfg.audio_track,False,stop)
        video_source=source
        if source.suffix.lower() not in ('.mp4','.mov','.mxf','.avi'):
            log('프리미어 호환 컨테이너로 영상만 복사 — 재인코딩 없음')
            video_source=output/'source_video.mov'
            run([binary('ffmpeg'),'-nostdin','-v','error','-y','-i',source,'-map','0:v:0','-c:v','copy','-an',video_source],stop)
        padding_image=None
        if padding_frames:
            from PIL import Image
            padding_image=output/'tail_blank.png'
            Image.new('RGB',(meta['width'],meta['height']),(0,0,0)).save(padding_image)
        write_xml(output/'premiere.xml',video_source,main_audio,meta,plan,
                  tail_padding_frames=padding_frames,padding_image=padding_image)
        # Always make the useful editing outputs available, even if MP4 rendering fails.
        summary=dict(version=VERSION,source=str(source),original_seconds=meta['duration'],kept_seconds=retained,
                     output_seconds=output_duration,padding_seconds=padding_frames/fps,
                     removed_seconds=meta['duration']-retained,clips=len(plan),captions=len(captions),
                     review_items=len(audit),proofread_items=proofread_items,warnings=warnings,status='awaiting_proofread',
                     online_queries=online.queries,online_page_reads=sum(r.get('status')=='page_read' for r in online.records),
                     team_rosters=[dict(team=r.get('team',''),checked_at=r.get('checked_at',''),url=r.get('url',''),
                                        status=r.get('status',''),entity_count=r.get('entity_count',0),members=r.get('members',[]))
                                   for r in roster_records])
        save_json(output/'summary.json',summary)
        write_report(output,summary,audit)
        current=source.stat()
        if (current.st_size,current.st_mtime_ns)!=(stat.st_size,stat.st_mtime_ns):
            raise RuntimeError('출력 중 원본 파일이 변경되었습니다. 이번 출력은 완료로 처리하지 않습니다.')
        log(f'분석 완료: 자막 {len(captions)}개 / 의심 {len(audit)}개. SRT 오탈자 검수 후 최종 출력하세요.')
        return output
    except Exception as exc:
        save_json(output/'error.json',dict(error=str(exc),type=type(exc).__name__))
        raise

def finalize_review(output,cfg,stop,log,defer_render=False):
    """Apply proofread SRT. Optionally leave NVENC rendering to a parallel worker."""
    output=Path(output).resolve()
    settings=json.loads((output/'settings.json').read_text(encoding='utf-8'))
    state=json.loads((output/'timeline.json').read_text(encoding='utf-8'))
    summary=json.loads((output/'summary.json').read_text(encoding='utf-8'))
    if summary.get('status') not in ('awaiting_proofread','reviewed','complete'):
        raise ValueError('검수 대기 중인 결과가 아닙니다. 먼저 새 영상을 분석하세요.')
    meta=state['meta']; plan=state['clips']; fps=float(Fraction(meta['fps']))
    captions=read_srt(output/'captions.srt')
    glossary_path=output/'glossary_used.json'
    glossary=json.loads(glossary_path.read_text(encoding='utf-8')) if glossary_path.is_file() else {}
    glossary['_source_context']=Path(settings['path']).stem
    for i,row in enumerate(captions):
        context=' '.join(c['text'] for c in captions[max(0,i-3):i+4])
        row['text']=normalize_proper_name_endings(row['text'],glossary,context)
    content_end=plan[-1]['end']/fps if plan else 0
    if any(row['start']<0 or row['end']>content_end+.05 for row in captions):
        raise ValueError('SRT 시간표가 편집 구간을 벗어났습니다. 시간표는 그대로 두고 자막 글자만 수정해 주세요.')
    from user_terms import learn_proofread_edits, ensure_shared_file
    original=read_srt(output/'captions_draft.srt') if (output/'captions_draft.srt').is_file() else []
    candidates=json.loads((output/'proper_noun_candidates.json').read_text(encoding='utf-8'))
    legacy_terms_path=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'OWAutoCut'/'고유명사_보정목록.txt'
    user_terms_path=ensure_shared_file(legacy_terms_path)
    learned,recorded_edits=learn_proofread_edits(
        original,captions,candidates,user_terms_path,glossary,Path(settings['path']).name)
    try:
        from user_terms import read_file,apply_to_dictionary
        from proofread_metrics import evaluate_history
        apply_to_dictionary(glossary,user_terms_path)
        corrections,_=read_file(user_terms_path)
        proofread_metrics=evaluate_history(user_terms_path.with_name('자막_검수_수정기록.jsonl'),
                                           corrections,glossary)
    except Exception as exc:
        proofread_metrics={'sample_count':0,'error':str(exc)}
    save_json(output/'proofread_metrics.json',proofread_metrics)
    captions=split_captions_to_fit(captions,meta['width'],meta['height'],cfg.font_size)
    write_srt(output/'captions.srt',captions)
    write_ass(output/'captions.ass',captions,meta['width'],meta['height'],cfg.font_size)
    if cfg.render:
        source=Path(settings['path'])
        if not source.is_file():raise ValueError('원본 영상 파일을 찾지 못했습니다.')
        stat=source.stat()
        if (stat.st_size,stat.st_mtime_ns)!=(settings['size'],settings['mtime']):
            raise ValueError('분석 후 원본 영상이 변경됐습니다. 원본을 되돌리거나 다시 분석해 주세요.')
        if defer_render:
            summary['status']='ready_to_render'
            log('자막 검수 완료 — 현재 영상 렌더와 겹쳐 다음 영상을 분석할 수 있도록 GPU 렌더를 대기열에 넣습니다.')
        else:
            render(source,output/'source_audio.wav',output,meta,plan,captions,cfg,stop,log,
                   tail_padding_frames=state.get('tail_padding_frames',0))
            summary['status']='complete'
            log('검수 완료 및 GPU 출력 완료')
    else:
        summary['status']='reviewed'
        log('검수 완료 — SRT/ASS/Premiere XML만 준비했습니다. MP4 자동 출력은 설정에서 꺼져 있습니다.')
    summary['captions']=len(captions)
    summary['proofread']=True
    summary['learned_corrections']=len(learned)
    summary['proofread_edits_recorded']=recorded_edits
    summary['proofread_metrics']=proofread_metrics
    save_json(output/'summary.json',summary)
    write_report(output,summary,json.loads((output/'review.json').read_text(encoding='utf-8')))
    if learned:log(f'검수에서 확정한 고유명사 교정 {len(learned)}건을 다음 작업용 메모장에 추가했습니다.')
    if recorded_edits:log(f'자막 검수 수정 {recorded_edits}건을 다음 작업용 기록에 저장했습니다.')
    return output

def render_review(output,stop,log):
    """Render a proofread output after its captions and review state are saved."""
    output=Path(output).resolve()
    settings=json.loads((output/'settings.json').read_text(encoding='utf-8'))
    state=json.loads((output/'timeline.json').read_text(encoding='utf-8'))
    summary=json.loads((output/'summary.json').read_text(encoding='utf-8'))
    if summary.get('status')!='ready_to_render':
        raise ValueError('렌더 대기 상태의 검수 결과가 아닙니다.')
    source=Path(settings['path'])
    if not source.is_file():raise ValueError('원본 영상 파일을 찾지 못했습니다.')
    stat=source.stat()
    if (stat.st_size,stat.st_mtime_ns)!=(settings['size'],settings['mtime']):
        raise ValueError('분석 후 원본 영상이 변경됐습니다. 원본을 되돌리거나 다시 분석해 주세요.')
    meta=state['meta'];plan=state['clips'];captions=read_srt(output/'captions.srt')
    cfg=Settings(**settings['settings'])
    render(source,output/'source_audio.wav',output,meta,plan,captions,cfg,stop,log,
           tail_padding_frames=state.get('tail_padding_frames',0))
    summary['status']='complete';save_json(output/'summary.json',summary)
    write_report(output,summary,json.loads((output/'review.json').read_text(encoding='utf-8')))
    log('GPU 출력 완료')
    return output

def _caption_grammar_flags(captions):
    """Conservative Korean prose checks; report suspicions without rewriting speech."""
    flags=[]
    repeated_exceptions={'맞아요','네','아니','그래','그렇죠','맞죠','응','아','어'}
    bad_particles=re.compile(r'(?:은는|는은|이가가|을를|를을|과와|와과|으로로|로으로)')
    timecode=re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?[,.]\d{1,3}(?!\d)')
    connective_endings=('는데','지만','고','서','니까','아서','어서','면서','려고','기 때문에','것 같아서','거든')
    dangling_particles=('은','는','이','가','을','를','에게','에서','으로','로','와','과','하고')
    for i,row in enumerate(captions):
        text=str(row.get('text','')).strip()
        if not text:continue
        reasons=[]
        if timecode.search(text):reasons.append('자막 문장 안에 타임코드가 남아 있음')
        if bad_particles.search(text):reasons.append('조사/어미가 겹쳐 문장 흐름 확인 필요')
        tokens=re.findall(r'[가-힣A-Za-z0-9]+',text)
        if any(a==b and a not in repeated_exceptions for a,b in zip(tokens,tokens[1:])):
            reasons.append('같은 단어가 연속 반복됨')
        next_gap=(captions[i+1]['start']-row['end']) if i+1<len(captions) else float('inf')
        if next_gap>=1.2 and not re.search(r'[.!?。！？]$',text):
            if text.endswith(connective_endings):reasons.append('연결 어미로 끝나 문장이 끊겼을 가능성')
            elif any(text.endswith(p) for p in dangling_particles):reasons.append('조사/연결 표현으로 끝나 문장이 끊겼을 가능성')
        for reason in reasons:flags.append((i,reason))
    return flags

def write_proofread_queue(output,captions,audit,plan,fps,harmonizations,candidates):
    """Create a short, prioritized checklist for flagged SRT lines."""
    flagged={}
    def add(index,reason,alternative='',suspect=''):
        if 0<=index<len(captions):
            row=flagged.setdefault(index,[])
            item=dict(reason=reason.strip(),alternative=alternative.strip(),suspect=suspect.strip())
            if item['reason'] and item not in row:row.append(item)
    for issue in audit:
        try:a,b=float(issue['start']),float(issue['end'])
        except (KeyError,TypeError,ValueError):continue
        if b<=a:continue
        spans=[(a,b)] if str(issue.get('reason','')).startswith('편집 타임라인') else remap(a,b,plan,fps)
        reason=str(issue.get('reason','자동 검수')); first=str(issue.get('first','')); second=str(issue.get('second',''))
        suspects=[]
        if second:
            left=re.findall(r'[가-힣A-Za-z0-9]+',first);right=re.findall(r'[가-힣A-Za-z0-9]+',second)
            for tag,i1,i2,j1,j2 in difflib.SequenceMatcher(None,left,right,autojunk=False).get_opcodes():
                if tag in ('replace','delete') and i2-i1<=2:suspects.extend(left[i1:i2])
        if not suspects and first and len(re.findall(r'\s',first))<2:suspects=[first]
        for x,y in spans:
            for index,caption in enumerate(captions):
                if caption['end']>x-.1 and caption['start']<y+.1:
                    if suspects:
                        for word in dict.fromkeys(suspects):add(index,reason,second,word)
                    else:add(index,reason,second,'')
    normalize_text=lambda value:re.sub(r'\s+','',str(value)).casefold()
    for item in harmonizations:
        context=normalize_text(item.get('context',''))
        if not context:continue
        for index,caption in enumerate(captions):
            if normalize_text(caption['text'])==context:
                add(index,f'표기 자동 통일: {item.get("from","")} → {item.get("to","")}',
                    item.get('from',''),item.get('to',''))
    for item in candidates:
        try:at=float(item.get('start',0))
        except (TypeError,ValueError):continue
        mapped=next((p['start']/fps+at-p['source_in']/fps for p in plan
                     if p['source_in']/fps<=at<p['source_out']/fps),None)
        if mapped is None:continue
        nearest=min(range(len(captions)),key=lambda i:abs((captions[i]['start']+captions[i]['end'])/2-mapped),default=None)
        if nearest is not None and abs((captions[nearest]['start']+captions[nearest]['end'])/2-mapped)<=5:
            add(nearest,'미확인 고유명사 후보: '+str(item.get('term','')),item.get('example',''),str(item.get('term','')))
    for index,reason in _caption_grammar_flags(captions):
        add(index,'비문 검사: '+reason,'','')
    lines=['자막 검수 우선 목록',
           '표시된 자막은 음성 인식 차이·미확인 고유명사·보수적 비문 검사 때문에 우선 확인할 항목입니다.',
           '이 목록은 오류를 모두 찾아내지는 못합니다. 전체 captions.srt도 확인해 주세요.', '']
    for index in sorted(flagged):
        caption=captions[index]
        lines.append(f'[{index+1}] {srt_time(caption["start"])}–{srt_time(caption["end"])}')
        lines.append('현재 자막: '+caption['text'])
        for finding in flagged[index]:
            lines.append('헷갈릴 수 있는 단어: '+finding['suspect'] if finding['suspect'] else '헷갈릴 수 있는 단어: 문장 전체')
            lines.append('확인 이유: '+finding['reason'])
            if finding['alternative']:lines.append('비교 인식/후보: '+finding['alternative'])
        lines.append('')
    lines.extend(['자동 통일된 이름:']+[f'{x.get("from","")} → {x.get("to","")}' for x in harmonizations])
    path=Path(output)/'proofread_queue.txt';path.write_text('\n'.join(lines).rstrip()+'\n',encoding='utf-8-sig')
    save_json(Path(output)/'proofread_indices.json',[
        dict(caption_index=i+1,findings=flagged[i]) for i in sorted(flagged)])
    return len(flagged)

def write_report(output,summary,audit):
    esc=lambda x:html.escape(str(x))
    warnings=''.join(f'<li>{esc(w)}</li>' for w in summary['warnings'])
    rows=''.join(f'<tr><td>{r["start"]:.1f}–{r["end"]:.1f}s</td><td>{esc(r["reason"])}</td><td>{esc(r.get("first",""))}</td><td>{esc(r.get("second",""))}</td></tr>' for r in audit)
    padding_info=(f"<p>끝부분 빈 구간: 검은 화면·무음 {summary['padding_seconds']/60:.1f}분</p>"
                  if summary.get('padding_seconds',0) else '')
    roster_rows=''.join(
        f'<li>{esc(item.get("team","팀"))} · 확인 {esc(item.get("checked_at",""))} · '
        f'{esc(item.get("entity_count",0))}명 · <a href="{esc(item.get("url",""))}">명단 출처</a></li>'
        for item in summary.get('team_rosters',[]) if item.get('status')=='roster_page_read')
    roster_info=(f'<h2>이번 영상의 팀 명단</h2><ul>{roster_rows}</ul><p>이 명단은 이 영상의 이름 인식 힌트로만 사용했습니다.</p>'
                 if roster_rows else '<p>이번 작업에서 온라인 팀 명단을 확인하지 못해 저장된 사전을 사용했습니다. 상세 상태: team_rosters.json</p>'
                 if summary.get('team_rosters') else '')
    metrics=summary.get('proofread_metrics',{})
    metrics_info=(f'<h2>교정 기록 평가</h2><p>맞춤법 교정 표본 {esc(metrics.get("sample_count",0))}줄 · '
                  f'CER {esc(metrics.get("cer_before_percent","—"))}% → 현재 교정목록 '
                  f'{esc(metrics.get("cer_with_current_rules_percent","—"))}% · '
                  f'고유명사 표본 {esc(metrics.get("proper_name_samples",0))}개</p>'
                  '<p>사용자가 실제로 고친 자막만 평가하며 전체 자막의 정확도를 뜻하지 않습니다.</p>'
                  if metrics else '')
    proofread_info=('<p><b>검수 대기:</b> captions.srt를 열어 글자를 교정하고 저장한 뒤 앱의 “검수 완료 → 최종 출력”을 누르세요. 시간표는 그대로 두세요.</p>'
                    if summary.get('status')=='awaiting_proofread' else '')
    page=f'''<!doctype html><html lang="ko"><meta charset="utf-8"><title>옵치 자동컷편집기 결과</title>
<style>body{{font:16px 'Malgun Gothic',sans-serif;background:#10151e;color:#edf1f8;max-width:1100px;margin:50px auto;padding:25px}}h1{{color:#ffa345}}table{{border-collapse:collapse;width:100%}}td,th{{padding:12px;border-bottom:1px solid #364050;text-align:left}}li{{margin:12px 0}}.stats{{font-size:24px;padding:25px;background:#202a39}}</style>
<h1>옵치 자동컷편집기 · 결과 보고서</h1><p>실험 버전 {VERSION} · {esc(summary['status'])}</p>
<div class="stats">{summary['original_seconds']/60:.1f}분 → {summary.get('output_seconds',summary['kept_seconds'])/60:.1f}분 · 원본 유지 {summary['kept_seconds']/60:.1f}분 · 자막 {summary['captions']}개</div>
{padding_info}{proofread_info}{roster_info}{metrics_info}
<p>우선 검수 목록: proofread_queue.txt ({summary.get('proofread_items',0)}개 자막 행) · 전체 교정은 captions.srt에서 합니다.</p>
<p>premiere.xml: 원본 참조 타임라인 / captions.srt: 편집 후 시간 기준 자막 / edited.mp4: 검수 완료 후 선택한 경우 출력</p>
<p>온라인 검색 {summary.get("online_queries",0)}회 · 본문 확인 {summary.get("online_page_reads",0)}건. 상세 출처: online_sources.json / 사용 사전: glossary_used.json</p>
<ul>{warnings}</ul><h2>자동 검수 기록</h2><p>음성 인식 항목의 시간은 원본 기준입니다. ‘편집 타임라인’ 항목만 컷 편집 후 시간입니다. 질문으로 작업을 멈추지 않습니다. 검수 기록이 비어 있어도 정확성을 보증하지 않습니다.</p>
<table><tr><th>시간</th><th>검사</th><th>채택된 문구</th><th>비교 인식</th></tr>{rows}</table></html>'''
    (Path(output)/'report.html').write_text(page,encoding='utf-8')
