"""Windows desktop launcher. Run with Python 3.11, not inside Premiere."""
from dataclasses import asdict, fields
from fractions import Fraction
import json
import os
from pathlib import Path
import queue
import threading
import time
import traceback
import wave
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from core import Settings, VERSION, save_json
from media import probe, run, binary, Cancelled
from user_terms import ensure_shared_file
from job_queue import normalize_videos, append_unique, same_video

APP_DIR=Path(__file__).resolve().parent
PROFILE=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'OWAutoCut'
PROFILE.mkdir(parents=True,exist_ok=True)
USER_TERMS_PATH=ensure_shared_file(PROFILE/'고유명사_보정목록.txt')
MODES={'아이치 목소리 등록 사용':'reference','분리된 마이크 트랙 사용':'mic','전체 음성 유지 (중계진 포함)':'all'}
EXTENSIONS={'.mp4','.mkv','.mov','.avi','.mxf','.webm'}

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('옵치 자동컷편집기'); self.geometry('1060x970'); self.minsize(940,860)
        icon_path=APP_DIR/'OWAutoCut.ico'
        if icon_path.is_file():self.iconbitmap(default=str(icon_path))
        self.configure(bg='#10151e'); self.events=queue.Queue(); self.stop=threading.Event(); self.worker=None
        self.last_output=None; self.video_queue=[]; self.advance_queue=False; self.last_source_dir=None; self.current_job_source=None
        self.render_active=False;self.render_queue=[];self.progress_running=False
        self.pending_preflight=None
        self.session_path=PROFILE/'last_session.json';self.session={}
        try:self.session=json.loads(self.session_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.session={}
        self.review_window=None; self.review_save_callback=None; self.review_close_callback=None
        self.cfg=Settings(); self.saved={}
        try:
            self.saved=json.loads((PROFILE/'settings.json').read_text(encoding='utf-8'))
            valid={f.name for f in fields(Settings)}
            self.cfg=Settings(**{k:v for k,v in self.saved.get('settings',{}).items() if k in valid})
            # Probe installed NVIDIA/AMD/Intel encoders for each MP4 output.
            self.cfg.video_encoder='auto'
            if self.saved.get('cut_logic_version') != 2:
                self.cfg.sample_seconds=2.0
                self.cfg.boundary_pad=3.0
            if self.saved.get('caption_style_version') != 2:
                self.cfg.font_size=Settings().font_size
        except (OSError,ValueError,TypeError): pass
        style=ttk.Style(self); style.theme_use('clam')
        style.configure('.',font=('Malgun Gothic',10),background='#182231',foreground='#f0f3f8')
        style.configure('TFrame',background='#10151e'); style.configure('TLabel',background='#10151e')
        style.configure('TEntry',fieldbackground='#202d3d',foreground='#f0f3f8',insertcolor='white')
        style.configure('TButton',padding=(12,8),background='#2c3a50')
        style.map('TButton',background=[('active','#405471')])
        style.configure('Accent.TButton',background='#db7927',foreground='white',font=('Malgun Gothic',11,'bold'))
        style.configure('TCheckbutton',background='#10151e')
        self.source=tk.StringVar(value=self.session.get('source','')); self.out=tk.StringVar(value=self.saved.get('output',str(Path.home()/'Videos'/'OWAutoCut_Output')))
        self.watch=tk.StringVar(value=self.saved.get('watch',''))
        mode_label=next((k for k,v in MODES.items() if v==self.cfg.mode),'아이치 목소리 등록 사용')
        self.mode=tk.StringVar(value=mode_label)
        self.maintrack=tk.StringVar(value=str(self.cfg.audio_track+1)); self.mictrack=tk.StringVar(value=str(self.cfg.mic_track+1))
        self.refstart=tk.StringVar(value='0'); self.refend=tk.StringVar(value='30')
        self.longtalk=tk.StringVar(value=str(self.cfg.long_talk)); self.minbreak=tk.StringVar(value=str(self.cfg.min_break))
        self.render=tk.BooleanVar(value=self.cfg.render)
        self.model=tk.StringVar(value=self.cfg.model)
        self.device=tk.StringVar(value=self.cfg.device)
        self.online=tk.BooleanVar(value=self.cfg.online_lookup)
        self.status=tk.StringVar(value='설정 후 자동 편집을 시작하세요. 원본 파일은 변경하지 않습니다.')
        from owac_join_47b900fb55d2c916.join_window import EditorTabs
        self.editor_tabs = EditorTabs(self)
        body = self.editor_tabs.automatic
        tk.Label(body,text='옵치 자동컷편집기',bg='#10151e',fg='#ffad58',font=('Malgun Gothic',24,'bold')).pack(anchor='w')
        ttk.Label(body,text=f'경기와 내 대화는 남기고, 대기는 자동으로 정리 · {VERSION} 실험 버전').pack(anchor='w',pady=(2,16))
        self.row(body,'원본 영상',self.source,self.choose_source)
        self.row(body,'결과 폴더',self.out,lambda:self.choose_dir(self.out))
        self.row(body,'자동 감시 폴더',self.watch,lambda:self.choose_dir(self.watch))
        self.info=ttk.Label(body,text='영상 선택 후 오디오 트랙 정보를 확인하세요.'); self.info.pack(anchor='w',pady=(4,12))
        sound=ttk.Frame(body); sound.pack(fill='x',pady=4)
        ttk.Label(sound,text='내 목소리 구분',width=15).pack(side='left')
        self.modebox=ttk.Combobox(sound,textvariable=self.mode,values=list(MODES),state='readonly',width=33)
        self.modebox.pack(side='left')
        self.modebox.bind('<<ComboboxSelected>>',self.update_mode_help)
        ttk.Label(sound,text='  완성본 오디오').pack(side='left')
        self.mainbox=ttk.Combobox(sound,textvariable=self.maintrack,values=['1'],width=4,state='readonly'); self.mainbox.pack(side='left',padx=5)
        ttk.Label(sound,text='마이크').pack(side='left')
        self.micbox=ttk.Combobox(sound,textvariable=self.mictrack,values=['1','2'],width=4,state='readonly'); self.micbox.pack(side='left',padx=5)
        self.modehelp=ttk.Label(body,text='',wraplength=930,justify='left')
        self.modehelp.pack(anchor='w',pady=(2,8))
        reference=ttk.Frame(body); reference.pack(fill='x',pady=5)
        ttk.Label(reference,text='최초 목소리 등록',width=15).pack(side='left')
        ttk.Entry(reference,textvariable=self.refstart,width=7).pack(side='left')
        ttk.Label(reference,text='초 ~ ').pack(side='left')
        ttk.Entry(reference,textvariable=self.refend,width=7).pack(side='left')
        ttk.Label(reference,text='초  (선택한 원본에서 혼자 말하는 5~60초)').pack(side='left')
        ttk.Button(reference,text='이 구간 등록',command=self.register_voice).pack(side='left',padx=8)
        self.refstatus=ttk.Label(body,text='목소리 등록됨' if Path(self.cfg.reference).is_file() else '목소리 미등록 · 중계진/BGM이 겹치지 않는 구간을 골라 최초 1회 등록하세요.')
        self.refstatus.pack(anchor='w',pady=(0,10))
        self.reference_controls=(reference,)
        options=ttk.Frame(body); options.pack(fill='x',pady=6)
        self.options=options
        self.update_mode_help()
        ttk.Label(options,text='대기 삭제 최소').pack(side='left'); ttk.Entry(options,textvariable=self.minbreak,width=5).pack(side='left',padx=6)
        ttk.Label(options,text='초    대기 중 발화 보존 기준').pack(side='left'); ttk.Entry(options,textvariable=self.longtalk,width=5).pack(side='left',padx=6)
        ttk.Label(options,text='초    한국어 모델').pack(side='left')
        ttk.Combobox(options,textvariable=self.model,values=['large-v3','medium','small'],state='readonly',width=12).pack(side='left',padx=6)
        acceleration=ttk.Frame(body); acceleration.pack(fill='x',pady=5)
        ttk.Label(acceleration,text='AI 처리').pack(side='left')
        ttk.Combobox(acceleration,textvariable=self.device,values=['auto','cuda','cpu'],state='readonly',width=7).pack(side='left',padx=6)
        ttk.Button(acceleration,text='장치 진단',command=self.gpu_diagnostics).pack(side='left',padx=5)
        ttk.Checkbutton(acceleration,text='작업마다 온라인 고유명사 확인',variable=self.online).pack(side='left',padx=6)
        ttk.Button(acceleration,text='검색 API 설정',command=self.configure_online).pack(side='left')
        self.rendercheck=ttk.Checkbutton(body,text='검수 완료 후 자막이 입혀진 MP4도 GPU 렌더링',variable=self.render,command=self.update_review_button_text)
        self.rendercheck.pack(anchor='w',pady=5)
        ttk.Label(body,text='항상 출력: 프리미어 XML + SRT + 검수 보고서  |  NVIDIA/AMD/Intel GPU 자동 선택 · 없으면 사유와 함께 CPU 사용').pack(anchor='w',pady=5)
        controls=ttk.Frame(body); controls.pack(fill='x',pady=12)
        self.startbtn=ttk.Button(controls,text='자동 편집 시작',style='Accent.TButton',command=self.start); self.startbtn.pack(side='left')
        self.watchbtn=ttk.Button(controls,text='폴더 감시 시작',command=self.start_watch); self.watchbtn.pack(side='left',padx=8)
        ttk.Button(controls,text='중단',command=self.cancel).pack(side='left')
        ttk.Button(controls,text='결과 열기',command=self.open_output).pack(side='right')
        ttk.Button(controls,text='이전 작업 불러오기',command=self.load_previous_output).pack(side='right',padx=8)
        ttk.Button(controls,text='고유명사 메모장',command=lambda:os.startfile(USER_TERMS_PATH)).pack(side='right',padx=8)
        ttk.Button(controls,text='자막 미리보기',command=lambda:os.startfile(APP_DIR/'caption_preview.png')).pack(side='right',padx=8)
        ttk.Button(controls,text='사용 설명',command=lambda:os.startfile(APP_DIR/'README.html')).pack(side='right',padx=8)
        review_controls=ttk.Frame(body); review_controls.pack(fill='x',pady=(0,8))
        ttk.Label(review_controls,text='원본 영상에서 Ctrl/Shift로 여러 편 선택 · 한 편씩 검수/출력 · 대기열은 재실행 후에도 복원',wraplength=1000).pack(anchor='w')
        review_actions=ttk.Frame(review_controls);review_actions.pack(fill='x',pady=(5,0))
        review_left=ttk.Frame(review_actions);review_left.pack(side='left')
        review_right=ttk.Frame(review_actions);review_right.pack(side='right')
        self.reviewbtn=ttk.Button(review_left,text='오탈자 관리',command=self.open_caption_review,state='disabled')
        self.reviewbtn.pack(side='left',padx=(0,8))
        self.reviewpointsbtn=ttk.Button(review_left,text='검수 우선목록',command=self.open_proofread_queue,state='disabled')
        self.reviewpointsbtn.pack(side='left',padx=(0,8))
        ttk.Button(review_left,text='교정 정확도 확인',command=self.show_proofread_metrics).pack(side='left')
        self.addqueuebtn=ttk.Button(review_right,text='다음 영상 추가',command=self.add_next_videos)
        self.addqueuebtn.pack(side='left',padx=(0,8))
        ttk.Button(review_right,text='대기열 관리',command=self.show_video_queue).pack(side='left',padx=(0,8))
        self.finalbtn=ttk.Button(review_right,text='검수 완료 → 최종 출력',command=self.finalize_output,state='disabled')
        self.finalbtn.pack(side='right')
        self.update_review_button_text()
        ttk.Label(body,text='작업 단계').pack(anchor='w',pady=(4,0))
        self.progress_text=tk.StringVar(value='대기 중')
        ttk.Label(body,textvariable=self.progress_text,wraplength=930).pack(anchor='w',pady=(2,4))
        self.progress=ttk.Progressbar(body,mode='indeterminate'); self.progress.pack(fill='x')
        ttk.Label(body,textvariable=self.status,wraplength=930).pack(anchor='w',pady=8)
        self.logbox=tk.Text(body,height=8,bg='#0b1018',fg='#b7cadf',font=('Malgun Gothic',10),relief='flat',wrap='word',state='disabled')
        self.logbox.pack(fill='both',expand=True)
        self.restore_previous_session()
        self.after(150,self.drain); self.protocol('WM_DELETE_WINDOW',self.close)
    def save_session(self):
        data={'source':self.source.get(),'output':self.out.get(),'last_output':self.last_output,
              'video_queue':self.video_queue,'current_job_source':self.current_job_source}
        try:save_json(self.session_path,data);self.session=data
        except OSError as exc:self.log(f'작업 기억 저장 실패: {exc}')
    def activate_previous_output(self,output):
        output=Path(output).resolve()
        summary_path=output/'summary.json'
        if not summary_path.is_file():raise ValueError('선택한 폴더에 summary.json이 없습니다. 작업 결과 폴더를 선택하세요.')
        summary=json.loads(summary_path.read_text(encoding='utf-8'))
        self.last_output=str(output)
        source=summary.get('source')
        if source and Path(source).is_file():
            self.source.set(source);self.last_source_dir=str(Path(source).parent)
            self.update_source_info(source)
        state=summary.get('status');reviewable=state in ('awaiting_proofread','reviewed','complete')
        self.reviewbtn.configure(state='normal' if reviewable else 'disabled')
        self.reviewpointsbtn.configure(state='normal' if reviewable else 'disabled')
        self.finalbtn.configure(state='normal' if state in ('awaiting_proofread','reviewed','complete','ready_to_render') else 'disabled')
        self.startbtn.configure(state='disabled' if state=='awaiting_proofread' else 'normal')
        self.watchbtn.configure(state='disabled' if state=='awaiting_proofread' else 'normal')
        self.status.set(f'이전 작업 복원됨 · {Path(source).name if source else output.name} · 상태: {state}')
        self.save_session()
        return summary
    def load_previous_output(self):
        folder=filedialog.askdirectory(initialdir=self.out.get(),title='이전 작업 결과 폴더 선택')
        if not folder:return
        try:self.activate_previous_output(folder)
        except Exception as exc:messagebox.showerror('이전 작업 불러오기',str(exc))
    def restore_previous_session(self):
        saved=self.session
        self.video_queue=normalize_videos(p for p in saved.get('video_queue',[]) if Path(p).is_file())
        if not self.video_queue and saved.get('source') and Path(saved['source']).is_file():
            self.video_queue=[saved['source']]
        if self.video_queue:
            self.source.set(self.video_queue[0]);self.last_source_dir=str(Path(self.video_queue[0]).parent)
            self.update_source_info(self.video_queue[0])
        output=saved.get('last_output')
        if not output or not Path(output,'summary.json').is_file():
            # Older versions did not persist the active result path. Recover the
            # newest completed analysis directly under the configured output root.
            try:
                candidates=[p for p in Path(self.out.get()).iterdir()
                            if p.is_dir() and (p/'summary.json').is_file()]
                output=str(max(candidates,key=lambda p:(p/'summary.json').stat().st_mtime).resolve()) if candidates else None
            except OSError:output=None
        if not output:
            if self.video_queue:self.status.set(f'대기열 복원됨 · {len(self.video_queue)}편. 첫 영상을 선택해 작업을 이어가세요.')
            return
        try:summary=self.activate_previous_output(output)
        except (OSError,ValueError):return
        state=summary.get('status')
        if self.video_queue and state!='awaiting_proofread':
            # A completed prior clip may be shown while the next queued source
            # is waiting to start. Keep the queue's next source selected.
            self.source.set(self.video_queue[0]);self.last_source_dir=str(Path(self.video_queue[0]).parent)
            self.update_source_info(self.video_queue[0])
        if state=='awaiting_proofread':
            self.status.set(f'이전 작업 복원됨 · 검수 대기: {Path(self.last_output).name} · 자막 검수를 계속하세요.')
        elif state=='ready_to_render':
            self.status.set(f'이전 작업 복원됨 · 자막 검수 완료, GPU 렌더 대기: {Path(self.last_output).name} · 최종 출력을 누르면 이어집니다.')
        elif state in ('reviewed','complete'):
            self.status.set(f'이전 작업 복원됨 · {"MP4 완료" if state=="complete" else "자막/XML 저장 완료"}: {Path(self.last_output).name} · 자막과 결과를 다시 열 수 있습니다.')
        else:self.status.set(f'이전 작업 결과를 찾았습니다: {self.last_output}')
        self.save_session()
    def update_mode_help(self, _event=None):
        mode=MODES[self.mode.get()]
        if mode=='reference':
            message='완성본 오디오에서 아이치 혼자 말하는 5~60초를 등록합니다. 분리 트랙이 없을 때 선택하세요.'
            self.micbox.configure(state='disabled')
            self.reference_controls[0].pack(fill='x',pady=5,before=self.options)
            self.refstatus.pack(anchor='w',pady=(0,10),before=self.options)
        elif mode=='mic':
            message='아이치 목소리만 담긴 분리 마이크 트랙을 고르세요. 해당 트랙의 음성을 아이치 발화로 간주합니다.'
            self.micbox.configure(state='readonly')
            self.reference_controls[0].pack_forget()
            self.refstatus.pack_forget()
        else:
            message='모든 음성을 아이치 발화로 취급합니다. 중계진 음성도 유지되며 자막 대상이 될 수 있습니다.'
            self.micbox.configure(state='disabled')
            self.reference_controls[0].pack_forget()
            self.refstatus.pack_forget()
        self.modehelp.configure(text=message)
    def update_review_button_text(self):
        if hasattr(self,'finalbtn'):
            self.finalbtn.configure(text='검수 완료 → MP4 렌더링' if self.render.get() else '검수 완료 → 자막/XML 저장')
    def gpu_diagnostics(self):
        def work():
            from hardware import diagnostics
            from media import VIDEO_ENCODERS, video_encoder_diagnostics
            report=diagnostics()
            checks=video_encoder_diagnostics(self.stop)
            report['video_encoders']={
                kind:{'name':VIDEO_ENCODERS.get(kind,('CPU x264','libx264'))[0],
                      'available':reason is None,'error':reason}
                for kind,reason in checks.items()}
            report['preferred_output']=next((kind for kind,reason in checks.items() if reason is None),'cpu')
            self.log(json.dumps(report,ensure_ascii=False))
        self.launch(work)
    def configure_online(self):
        from online import search_key,set_search_key
        import webbrowser
        win=tk.Toplevel(self);win.title('온라인 고유명사 검색 설정');win.geometry('680x380');win.configure(bg='#10151e')
        box=ttk.Frame(win,padding=22);box.pack(fill='both',expand=True)
        ttk.Label(box,text='Brave Search API 키',font=('Malgun Gothic',14,'bold')).pack(anchor='w')
        ttk.Label(box,text='옵틱스 · 나무위키 · 리퀴피디아 · 블리자드 검색에 사용합니다.\n검색 서비스 요금은 해당 서비스 계정에 따릅니다. 영상/음성은 보내지 않습니다.',wraplength=625).pack(anchor='w',pady=9)
        key=tk.StringVar();ttk.Entry(box,textvariable=key,show='*',width=65).pack(fill='x')
        ttk.Label(box,text='현재 키: '+('설정됨 (값은 표시하지 않음)' if search_key() else '미설정')).pack(anchor='w',pady=6)
        budget=tk.StringVar(value=str(self.cfg.search_budget));row=ttk.Frame(box);row.pack(fill='x')
        ttk.Label(row,text='영상 한 편당 검색 요청 상한').pack(side='left')
        ttk.Spinbox(row,from_=1,to=200,textvariable=budget,width=6).pack(side='left',padx=8)
        ttk.Label(box,text='키 없이도 편집은 진행하지만, 미확인 이름 검색은 실행되지 않습니다.\n차단된 사이트는 우회하지 않으며, 검색 요약과 본문 확인을 따로 기록합니다.',wraplength=625).pack(anchor='w',pady=9)
        def save():
            try:
                value=int(budget.get())
                if not 1<=value<=200:raise ValueError('검색 한도는 1~200 사이로 입력하세요.')
                if key.get().strip():set_search_key(key.get().strip())
                self.cfg.search_budget=value;self.settings();win.destroy()
            except Exception as exc:messagebox.showerror('설정 저장 실패',str(exc),parent=win)
        controls=ttk.Frame(box);controls.pack(fill='x',pady=8)
        ttk.Button(controls,text='API 키 발급 페이지',command=lambda:webbrowser.open('https://api-dashboard.search.brave.com/')).pack(side='left')
        ttk.Button(controls,text='저장',command=save).pack(side='right')
    def row(self,parent,label,var,command):
        frame=ttk.Frame(parent); frame.pack(fill='x',pady=3)
        ttk.Label(frame,text=label,width=15).pack(side='left'); ttk.Entry(frame,textvariable=var).pack(side='left',fill='x',expand=True)
        ttk.Button(frame,text='선택',command=command).pack(side='left',padx=(8,0))
    def choose_dir(self,var):
        p=filedialog.askdirectory()
        if p: var.set(p)
    def choose_source(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo('영상 작업 중','현재 영상의 검수·출력이 끝난 뒤 다음 대기열을 선택하세요.');return
        if self.last_output and Path(self.last_output,'summary.json').is_file():
            try:pending=json.loads(Path(self.last_output,'summary.json').read_text(encoding='utf-8')).get('status')=='awaiting_proofread'
            except (OSError,ValueError):pending=False
            if pending:
                messagebox.showinfo('검수 대기','현재 영상의 자막 검수와 출력을 마친 뒤 다음 영상을 선택하세요.');return
        initial=self.last_source_dir or (str(Path(self.source.get()).parent) if self.source.get() else str(Path.home()/'Videos'))
        paths=filedialog.askopenfilenames(initialdir=initial,filetypes=[('영상','*.mp4 *.mkv *.mov *.avi *.webm *.mxf'),('모든 파일','*.*')])
        if not paths:return
        self.video_queue=normalize_videos(paths)
        p=self.video_queue[0];self.last_source_dir=str(Path(p).parent);self.source.set(p)
        self.save_session()
        self.update_source_info(p)
    def show_video_queue(self):
        from job_queue import open_video_queue
        open_video_queue(self)
    def show_proofread_metrics(self):
        from proofread_metrics import evaluate_history,format_metrics
        from user_terms import read_file,apply_to_dictionary
        try:
            corrections,_=read_file(USER_TERMS_PATH)
            dictionary=json.loads((APP_DIR/'dictionary.json').read_text(encoding='utf-8'))
            apply_to_dictionary(dictionary,USER_TERMS_PATH)
            metrics=evaluate_history(USER_TERMS_PATH.with_name('자막_검수_수정기록.jsonl'),corrections,dictionary)
            if self.last_output:
                save_json(Path(self.last_output)/'proofread_metrics.json',metrics)
            messagebox.showinfo('교정 정확도 확인',format_metrics(metrics),parent=self)
        except Exception as exc:messagebox.showerror('교정 기록 분석 실패',str(exc),parent=self)
    def add_next_videos(self):
        """Append sources to the current batch without interrupting a render."""
        initial=self.last_source_dir or (str(Path(self.source.get()).parent) if self.source.get() else str(Path.home()/'Videos'))
        paths=filedialog.askopenfilenames(parent=self,initialdir=initial,
            filetypes=[('영상','*.mp4 *.mkv *.mov *.avi *.webm *.mxf'),('모든 파일','*.*')])
        if not paths:return
        if not self.video_queue:
            active=self.current_job_source or self.source.get()
            if active and Path(active).is_file():self.video_queue.append(str(Path(active).resolve()))
        added=append_unique(self.video_queue,paths)
        if not added:
            self.status.set('선택한 영상은 이미 대기열에 있습니다.');return
        active=self.current_job_source or self.source.get()
        if not active or not Path(active).is_file():
            self.source.set(added[0]);self.update_source_info(added[0])
        self.last_source_dir=str(Path(added[-1]).parent);self.save_session()
        current=self.source.get()
        if current and Path(current).is_file():self.update_source_info(current)
        self.status.set(f'다음 영상 {len(added)}편을 대기열에 추가했습니다. 현재 렌더 완료 후 이어서 작업합니다.')
        if self.render_active and not (self.worker and self.worker.is_alive()) and self.video_queue:
            self.after(250,self.start)
    def update_source_info(self,p):
        try:
            meta=probe(p); numbers=[str(i+1) for i in range(len(meta['audios']))]
            self.mainbox.configure(values=numbers); self.micbox.configure(values=numbers)
            if self.maintrack.get() not in numbers:self.maintrack.set('1')
            if self.mictrack.get() not in numbers:self.mictrack.set(numbers[-1])
            desc=' / '.join(f'{i+1}: {s.get("tags",{}).get("title","이름 없음")} ({s["channels"]}ch)' for i,s in enumerate(meta['audios']))
            queued=f' · 대기열 {len(self.video_queue)}편' if self.video_queue else ''
            self.info.configure(text=f'{meta["duration"]/60:.1f}분 · {meta["width"]}×{meta["height"]} · 오디오 {desc}{queued}')
        except Exception as exc: messagebox.showerror('영상 확인 실패',str(exc))
    def settings(self):
        cfg=Settings(**asdict(self.cfg)); cfg.mode=MODES[self.mode.get()]
        cfg.audio_track=int(self.maintrack.get())-1; cfg.mic_track=int(self.mictrack.get())-1
        cfg.long_talk=float(self.longtalk.get()); cfg.min_break=float(self.minbreak.get()); cfg.render=self.render.get(); cfg.model=self.model.get(); cfg.device=self.device.get(); cfg.video_encoder='auto'; cfg.online_lookup=self.online.get()
        if not 3<=cfg.long_talk<=600 or not 5<=cfg.min_break<=600: raise ValueError('긴 발화는 3~600초, 대기 삭제 최소는 5~600초로 입력하세요.')
        self.cfg=cfg
        save_json(PROFILE/'settings.json',dict(settings=asdict(cfg),output=self.out.get(),watch=self.watch.get(),caption_style_version=2,cut_logic_version=2))
        self.save_session()
        return cfg
    def launch(self,work):
        if self.worker and self.worker.is_alive(): return
        self.stop.clear(); self.startbtn.configure(state='disabled'); self.watchbtn.configure(state='disabled')
        self.reviewbtn.configure(state='disabled'); self.reviewpointsbtn.configure(state='disabled')
        self.finalbtn.configure(state='disabled')
        self.progress.stop();self.progress.configure(mode='indeterminate',maximum=100,value=0)
        self.progress_text.set('작업 준비 중 · 현재 단계를 확인하고 있습니다.')
        if not self.progress_running:self.progress.start(12);self.progress_running=True
        def wrapped():
            try: work()
            except Cancelled: self.events.put(('log','중단했습니다. 완료된 분석은 다음 실행에 재사용됩니다.'))
            except Exception as exc:
                (PROFILE/'last_error.txt').write_text(traceback.format_exc(),encoding='utf-8')
                self.events.put(('error',str(exc)))
            finally: self.events.put(('done',None))
        self.worker=threading.Thread(target=wrapped,daemon=True); self.worker.start()
    def log(self,text):self.events.put(('log',text))
    def update_progress_display(self,text):
        import re
        percent=re.search(r'(화면 분석|발화 구간 분석|목소리 비교)[^\n]*?(\d{1,3})%',text)
        count=re.search(r'(자막 작성·음성 재검수|MP4 출력)\s*(\d+)\s*/\s*(\d+)',text)
        if percent:
            label,number=percent.group(1),min(100,int(percent.group(2)))
            self.progress.stop();self.progress.configure(mode='determinate',maximum=100,value=number)
            self.progress_text.set(f'{label} · {number}%')
        elif count:
            label,current,total=count.group(1),int(count.group(2)),max(1,int(count.group(3)))
            self.progress.stop();self.progress.configure(mode='determinate',maximum=total,value=min(current,total))
            self.progress_text.set(f'{label} · {current}/{total} 구간 완료')
        else:
            stages=('분석용 오디오 생성','화면 모델 준비','화면 모델 다운로드','화면 분석','발화 구간 분석',
                    '목소리 비교 모델 준비','한국어 자막 모델','MP4 출력','게임 소리 판정','자막 검수')
            if self.progress.cget('mode')!='indeterminate':
                self.progress.stop();self.progress.configure(mode='indeterminate')
                if self.progress_running:self.progress.start(12)
            phase=next((stage for stage in stages if stage in text),text)
            self.progress_text.set(phase)
    def register_voice(self):
        if self.worker and self.worker.is_alive():return
        try:
            source=Path(self.source.get()); a=float(self.refstart.get()); b=float(self.refend.get()); track=int(self.maintrack.get())-1
            meta=probe(source)
            if a<0 or not 5<=b-a<=60 or b>meta['duration']: raise ValueError('영상 안의 5~60초 구간을 지정하세요.')
        except Exception as exc:messagebox.showerror('목소리 등록',str(exc));return
        def work():
            temp=PROFILE/'voice.pending.wav'; target=PROFILE/'voice.wav'
            run([binary('ffmpeg'),'-nostdin','-v','error','-y','-ss',str(a),'-i',source,'-t',str(b-a),'-map',f'0:a:{track}',
                 '-ac','1','-ar','16000','-c:a','pcm_s16le',temp],self.stop)
            temp.replace(target); self.events.put(('registered',str(target)))
        self.launch(work)
    def start(self):
        try:
            cfg=self.settings(); source=Path(self.source.get()); out=self.out.get()
            if not source.is_file():raise ValueError('원본 영상을 선택하세요.')
            if not self.video_queue or not same_video(self.video_queue[0],source):
                self.video_queue=[str(source.resolve())]
            source=Path(self.video_queue[0]);self.source.set(str(source));self.advance_queue=False
            self.current_job_source=str(source.resolve())
            if not out:raise ValueError('결과 폴더를 선택하세요.')
            self.save_session()
        except Exception as exc:messagebox.showerror('설정 확인',str(exc));return
        self.pending_preflight=None
        def work():
            from preflight import check_job
            report=check_job(source,out,cfg,self.log,self.stop)
            self.events.put(('preflight_result',(report,source,out,cfg)))
        self.launch(work)
    def resolve_preflight(self):
        if not self.pending_preflight:return
        if self.worker and self.worker.is_alive():
            self.after(150,self.resolve_preflight);return
        report,source,out,cfg=self.pending_preflight;self.pending_preflight=None
        lines=[f'{"✓" if item["ok"] else ("⚠" if item.get("warning") else "✗")} {item["label"]}: {item["detail"]}'
               for item in report.get('checks',[])]
        dialog=tk.Toplevel(self);dialog.title('작업 전 점검');dialog.geometry('760x560');dialog.minsize(620,420)
        dialog.transient(self);dialog.grab_set()
        panel=ttk.Frame(dialog,padding=18);panel.pack(fill='both',expand=True)
        ttk.Label(panel,text='작업 전 점검',font=('Malgun Gothic',15,'bold')).pack(anchor='w')
        heading='문제를 확인하고 설정을 고친 뒤 다시 시작하세요.' if report.get('errors') else '필요한 파일과 장치를 점검했습니다.'
        ttk.Label(panel,text=heading,wraplength=700).pack(anchor='w',pady=(5,10))
        area=ttk.Frame(panel);area.pack(fill='both',expand=True)
        details=tk.Text(area,wrap='word',font=('Malgun Gothic',10),bg='#121b27',fg='#eaf0f7',relief='flat',padx=12,pady=10)
        scroll=ttk.Scrollbar(area,orient='vertical',command=details.yview);details.configure(yscrollcommand=scroll.set)
        details.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
        details.insert('1.0','\n'.join(lines));details.configure(state='disabled')
        buttons=ttk.Frame(panel);buttons.pack(fill='x',pady=(12,0))
        def begin():
            dialog.destroy();self.progress_text.set('영상 분석을 시작합니다.')
            def actual_work():
                from pipeline import process
                result=process(source,out,cfg,self.stop,self.log);self.events.put(('result',str(result)))
            self.launch(actual_work)
        ttk.Button(buttons,text='닫기',command=dialog.destroy).pack(side='right')
        if not report.get('errors'):
            ttk.Button(buttons,text='작업 시작',style='Accent.TButton',command=begin).pack(side='right',padx=(0,8))
        else:self.status.set('사전 점검에서 해결할 문제가 발견됐습니다.')
    def open_caption_review(self):
        self._open_caption_window(False)
    def open_proofread_queue(self):
        self._open_caption_window(True)
    def _open_caption_window(self,suspect_only=False):
        from caption_review import open_caption_window
        open_caption_window(self,suspect_only)
    def finalize_output(self):
        if not self.last_output:return
        if self.review_close_callback:self.review_close_callback()
        try:cfg=self.settings();output=Path(self.last_output)
        except Exception as exc:messagebox.showerror('설정 확인',str(exc));return
        try:status=json.loads((output/'summary.json').read_text(encoding='utf-8')).get('status')
        except (OSError,ValueError):status=None
        if status=='ready_to_render':
            self.queue_render(output);return
        def work():
            from pipeline import finalize_review
            result=finalize_review(output,cfg,self.stop,self.log,defer_render=cfg.render)
            if cfg.render:self.events.put(('render_requested',str(result)))
            self.events.put(('finalized',str(result)))
        self.launch(work)
    def queue_render(self,output):
        output=str(Path(output).resolve())
        if self.render_active:
            if output not in self.render_queue:self.render_queue.append(output)
            return
        self.render_active=True
        render_log = self.editor_tabs.begin_auto_render(output)
        self.progress.stop();self.progress.configure(mode='indeterminate')
        self.progress_text.set('MP4 렌더링을 준비하고 있습니다.')
        if not self.progress_running:self.progress.start(12);self.progress_running=True
        def work():
            try:
                from pipeline import render_review
                result=render_review(output,self.stop,render_log)
                self.events.put(('render_done',str(result)))
            except Exception as exc:
                (PROFILE/'last_error.txt').write_text(traceback.format_exc(),encoding='utf-8')
                self.events.put(('render_error',(output,str(exc))))
        threading.Thread(target=work,daemon=True).start()
    def start_watch(self):
        try:
            cfg=self.settings(); folder=Path(self.watch.get()).resolve(); out=Path(self.out.get()).resolve()
            if not self.watch.get() or not folder.is_dir():raise ValueError('감시할 폴더를 선택하세요.')
            if out==folder:raise ValueError('입력과 결과 폴더는 다르게 지정하세요.')
            if cfg.mode=='reference' and not Path(cfg.reference).is_file():raise ValueError('먼저 목소리를 등록하세요.')
        except Exception as exc:messagebox.showerror('설정 확인',str(exc));return
        self.video_queue=[]
        self.save_session()
        def work():
            from pipeline import process
            ledger_path=PROFILE/'watch_history.json'
            try:ledger=json.loads(ledger_path.read_text(encoding='utf-8'))
            except (OSError,ValueError):ledger={}
            observed={};self.log(f'폴더 감시 중 — {cfg.watch_seconds}초간 크기/수정 시간이 바뀌지 않은 영상을 처리합니다.')
            while not self.stop.is_set():
                for path in sorted(folder.iterdir()):
                    if self.stop.is_set():raise Cancelled()
                    if not path.is_file() or path.suffix.lower() not in EXTENSIONS:continue
                    try:st=path.stat()
                    except OSError:continue
                    sig=f'{st.st_size}:{st.st_mtime_ns}';key=str(path.resolve())
                    if ledger.get(key,{}).get('signature')==sig:continue
                    previous=observed.get(key)
                    if not previous or previous[0]!=sig:observed[key]=(sig,time.monotonic());continue
                    if time.monotonic()-previous[1]<cfg.watch_seconds:continue
                    self.log(f'자동 작업 시작: {path.name}')
                    try:
                        self.current_job_source=str(path.resolve());self.source.set(self.current_job_source)
                        result=process(path,out,cfg,self.stop,self.log)
                        self.events.put(('result',str(result))); state='awaiting_proofread'
                    except Cancelled:raise
                    except Exception as exc:
                        self.log(f'실패: {path.name} — {exc} / 이 파일은 반복 재시도하지 않습니다. 개별 시작으로 재시도하세요.');state='failed'
                        (PROFILE/'last_error.txt').write_text(traceback.format_exc(),encoding='utf-8')
                    ledger[key]={'signature':sig,'state':state};save_json(ledger_path,ledger)
                    if state=='awaiting_proofread':
                        self.log('검수할 결과를 만들었습니다. 자막 검수가 끝날 때까지 폴더 감시를 멈춥니다.')
                        return
                self.stop.wait(5)
        self.launch(work)
    def cancel(self):
        self.stop.set();self.status.set('중단 요청됨 — 현재 모델 호출/다운로드가 끝나면 중단됩니다.')
    def drain(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind in ('log','error'):
                    if kind=='log':self.update_progress_display(payload)
                    self.status.set(payload);self.logbox.configure(state='normal');self.logbox.insert('end',time.strftime('%H:%M:%S')+'  '+payload+'\n');self.logbox.see('end');self.logbox.configure(state='disabled')
                    if kind=='error':messagebox.showerror('작업 실패',payload+'\n\n오류 기록: '+str(PROFILE/'last_error.txt'))
                elif kind=='done':
                    self.startbtn.configure(state='normal');self.watchbtn.configure(state='normal')
                    if not self.render_active and not self.render_queue:
                        self.progress.stop();self.progress_running=False
                        if self.pending_preflight is None:self.progress_text.set('작업이 종료되었습니다.')
                    if self.last_output and Path(self.last_output,'summary.json').is_file():
                        try:last_status=json.loads(Path(self.last_output,'summary.json').read_text(encoding='utf-8')).get('status')
                        except (OSError,ValueError):last_status=None
                        pending=last_status=='awaiting_proofread'
                        reviewable=last_status in ('awaiting_proofread','reviewed','complete')
                        self.reviewbtn.configure(state='normal' if reviewable else 'disabled')
                        self.reviewpointsbtn.configure(state='normal' if reviewable else 'disabled')
                        can_render=last_status in ('awaiting_proofread','reviewed','complete','ready_to_render')
                        self.finalbtn.configure(state='normal' if can_render and not (self.render_active and last_status=='ready_to_render') else 'disabled')
                        self.startbtn.configure(state='disabled' if pending else 'normal')
                        self.watchbtn.configure(state='disabled' if pending else 'normal')
                    if self.advance_queue:
                        self.advance_queue=False;self.after(250,self.start)
                    if self.pending_preflight is not None:self.after(100,self.resolve_preflight)
                elif kind=='preflight_result':
                    self.pending_preflight=payload
                elif kind=='registered':self.cfg.reference=payload;self.refstatus.configure(text='목소리 등록됨 · 이후 영상에서 이 목소리로 비교합니다.');self.settings()
                elif kind=='result':
                    self.last_output=payload
                    self.save_session()
                    self.status.set('분석 완료 — 자막 오탈자 검수 후 “검수 완료 → 최종 출력”을 누르세요.')
                    self.reviewbtn.configure(state='normal');self.reviewpointsbtn.configure(state='normal');self.finalbtn.configure(state='normal')
                    self.startbtn.configure(state='disabled');self.watchbtn.configure(state='disabled')
                elif kind=='finalized':
                    self.last_output=payload;self.reviewbtn.configure(state='disabled');self.reviewpointsbtn.configure(state='disabled');self.finalbtn.configure(state='disabled')
                    finished_source=self.current_job_source or self.source.get()
                    if self.video_queue and same_video(self.video_queue[0],finished_source):
                        self.video_queue.pop(0)
                    self.current_job_source=None
                    if self.video_queue:
                        self.source.set(self.video_queue[0]);self.last_source_dir=str(Path(self.video_queue[0]).parent)
                        self.update_source_info(self.video_queue[0]);self.advance_queue=True
                        self.status.set(f'현재 자막 검수 완료 · 렌더링은 별도 진행 · 대기열 {len(self.video_queue)}편 중 다음 영상을 분석합니다.')
                    else:
                        if self.render_active:self.status.set('자막 검수 완료 · 영상 렌더링 중입니다. 다음 영상을 추가하면 분석을 겹쳐 진행합니다.')
                        self.source.set('');self.info.configure(text='현재 대기열 완료 · 다음 영상 추가로 렌더 중에도 분석을 이어갈 수 있습니다.')
                    self.save_session()
                    self.save_session()
                elif kind=='render_requested':self.queue_render(payload)
                elif kind=='render_progress':
                    self.editor_tabs.auto_progress(*payload)
                elif kind=='render_done':
                    self.editor_tabs.end_auto_render(payload, True)
                    self.render_active=False
                    if os.path.normcase(os.path.abspath(payload))==os.path.normcase(os.path.abspath(self.last_output or '')):
                        self.reviewbtn.configure(state='normal');self.reviewpointsbtn.configure(state='normal');self.finalbtn.configure(state='disabled')
                        self.status.set(f'GPU 렌더링 완료: {Path(payload).name}')
                    if self.render_queue:
                        next_output=self.render_queue.pop(0);self.queue_render(next_output)
                    elif not (self.worker and self.worker.is_alive()):self.progress.stop();self.progress_running=False
                    self.save_session()
                elif kind=='render_error':
                    self.editor_tabs.end_auto_render(payload[0], False)
                    output,error=payload;self.render_active=False
                    self.status.set(f'렌더 실패 · {error}')
                    if os.path.normcase(os.path.abspath(output))==os.path.normcase(os.path.abspath(self.last_output or '')):
                        self.finalbtn.configure(state='normal')
                    messagebox.showerror('GPU 렌더 실패',error+'\n\n오류 기록: '+str(PROFILE/'last_error.txt'))
                    if self.render_queue:
                        next_output=self.render_queue.pop(0);self.queue_render(next_output)
                    elif not (self.worker and self.worker.is_alive()):self.progress.stop();self.progress_running=False
        except queue.Empty:pass
        self.after(150,self.drain)
    def open_output(self):
        target=self.last_output or self.out.get();Path(target).mkdir(parents=True,exist_ok=True);os.startfile(target)
    def close(self):
        if not self.editor_tabs.may_close(): return
        self.save_session()
        if (self.worker and self.worker.is_alive()) or self.render_active:
            self.cancel();messagebox.showinfo('작업 중','중단 처리가 끝난 뒤 창을 닫아 주세요.');return
        self.destroy()

if __name__=='__main__':App().mainloop()
