"""OW AutoCut workspace for already-cut recordings."""
import json
import os
import queue
import re
import threading
from dataclasses import fields
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import Settings, save_json
from media import Cancelled, probe
from .progress import ProgressLog, ProgressView

PROFILE = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'OWAutoCut'
FILETYPES = [('녹화 영상', '*.mp4 *.mkv *.mov *.mxf *.avi *.webm *.m4v *.ts'), ('모든 파일', '*.*')]
MIC, VOICE = '분리 마이크 트랙', '등록된 내 목소리'
STAMP = re.compile(r'(?<!\d)(20\d\d)[-. _]?(\d\d)[-. _]?(\d\d)[ T_-]+(\d\d)[-:. _]?(\d\d)[-:. _]?(\d\d)(?!\d)')


def recording_time(path):
    match = STAMP.search(path.stem)
    if match:
        try:
            return datetime(*map(int, match.groups())).timestamp()
        except ValueError:
            pass
    return path.stat().st_mtime


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


class EditorTabs(ttk.Notebook):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.join = None
        self.render_view = None
        self.render_output = None
        self.automatic = ttk.Frame(self, padding=24)
        self.manual = ttk.Frame(self)
        self.add(self.automatic, text='자동 컷편집')
        self.add(self.manual, text='클립 이어붙이기 + 자막')
        self.pack(fill='both', expand=True)
        self.bind('<<NotebookTabChanged>>', self.open_selected)

    def open_selected(self, _event=None):
        if self.select() == str(self.manual) and self.join is None:
            self.join = JoinPanel(self.manual, self)
            self.join.pack(fill='both', expand=True)

    def may_close(self):
        if self.join is None:
            return True
        return self.join.may_close()

    def begin_auto_render(self, output):
        self.render_output = str(output)
        if self.render_view is None:
            self.render_view = ProgressView(self.automatic, self.play_auto_render)
            self.render_view.pack(fill='x', before=self.automatic.winfo_children()[0])
        self.render_view.begin('자막 MP4 출력 준비')
        def notify(sample):
            self.app.events.put(('render_progress', (output, sample)))
        return ProgressLog(self.app.log, notify)

    def play_auto_render(self):
        video = Path(self.render_output) / 'edited.mp4'
        if video.is_file():os.startfile(video)

    def auto_progress(self, output, sample):
        if self.render_view is not None and str(output) == self.render_output:
            self.render_view.update_sample(sample)

    def end_auto_render(self, output, success):
        if self.render_view is not None and str(output) == self.render_output:
            self.render_view.finish('자막 MP4 저장 완료' if success else 'MP4 출력 중단',
                                    str(Path(output) / 'edited.mp4') if success else '', success)


class JoinPanel(ttk.Frame):
    def __init__(self, parent, tabs):
        super().__init__(parent)
        self.tabs = tabs
        PROFILE.mkdir(parents=True, exist_ok=True)
        self.session_path = PROFILE / 'joined_session.json'
        saved = read_json(self.session_path)
        original = read_json(PROFILE / 'settings.json')
        settings = original.get('settings', {})
        self.cfg = Settings(**{f.name: settings[f.name] for f in fields(Settings) if f.name in settings})
        self.paths = [Path(p) for p in saved.get('paths', []) if Path(p).is_file()]
        self.manual_order = saved.get('manual_order', False)
        self.last_output = saved.get('last_output')
        self.review_window = self.review_save_callback = self.review_close_callback = None
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.worker = None
        self.dest = tk.StringVar(value=saved.get('dest') or original.get('output') or str(Path.home() / 'Videos' / 'OWAutoCut_Output'))
        default_voice = self.cfg.reference or str(PROFILE / 'voice.wav')
        self.voice = tk.StringVar(value=saved.get('voice', default_voice))
        mode = VOICE if self.cfg.mode == 'reference' and Path(default_voice).is_file() else MIC
        self.mode = tk.StringVar(value=saved.get('mode', mode))
        self.main_track = tk.StringVar(value=str(saved.get('main', self.cfg.audio_track + 1)))
        self.mic_track = tk.StringVar(value=str(saved.get('mic', self.cfg.mic_track + 1)))
        self.model = tk.StringVar(value=saved.get('model', self.cfg.model))
        self.status = tk.StringVar(value='클립을 추가하고 재생 순서를 확인하세요.')
        self.reporter = ProgressLog(self.log, lambda sample: self.events.put(('progress', sample)))
        self.track_info = tk.StringVar()
        box = ttk.Frame(self, padding=18)
        box.pack(fill='both', expand=True)
        ttk.Label(box, text='클립 이어붙이기 + 자막', font=('Malgun Gothic', 19, 'bold')).pack(anchor='w')
        ttk.Label(box, text='위에서 아래 순서로 모든 클립을 이어 붙입니다. 녹화 파일명에 시각이 없으면 수정 시간을 사용합니다.').pack(anchor='w', pady=(3,9))
        top = ttk.Frame(box)
        top.pack(fill='x')
        for title, fn in [('클립 추가', self.add), ('녹화 순서로 정렬', self.sort), ('▲ 위로', lambda:self.move(-1)),
                          ('▼ 아래로', lambda:self.move(1)), ('목록에서 빼기', self.remove)]:
            ttk.Button(top, text=title, command=fn).pack(side='left', padx=(0,5))
        area = ttk.Frame(box)
        area.pack(fill='both', expand=True, pady=7)
        self.listing = ttk.Treeview(area, columns=('n','name','time'), show='headings', height=9, selectmode='browse')
        for key, title, width in [('n','순서',48), ('name','클립',420), ('time','정렬 시각',156)]:
            self.listing.heading(key, text=title)
            self.listing.column(key, width=width, stretch=key=='name')
        bar = ttk.Scrollbar(area, command=self.listing.yview)
        self.listing.configure(yscrollcommand=bar.set)
        self.listing.pack(side='left', fill='both', expand=True)
        bar.pack(side='right', fill='y')
        audio = ttk.Frame(box)
        audio.pack(fill='x', pady=3)
        ttk.Label(audio, text='자막 음성').pack(side='left')
        modes = ttk.Combobox(audio, textvariable=self.mode, values=(MIC,VOICE), width=18, state='readonly')
        modes.pack(side='left', padx=5)
        modes.bind('<<ComboboxSelected>>', lambda _:self.set_voice_controls())
        ttk.Label(audio, text='완성본 트랙').pack(side='left')
        ttk.Spinbox(audio, from_=1, to=64, width=4, textvariable=self.main_track).pack(side='left', padx=5)
        ttk.Label(audio, text='마이크 트랙').pack(side='left')
        self.mic_box = ttk.Spinbox(audio, from_=1, to=64, width=4, textvariable=self.mic_track)
        self.mic_box.pack(side='left', padx=5)
        ttk.Label(audio, text='자막 모델').pack(side='left', padx=(12,0))
        ttk.Combobox(audio, values=('large-v3','small'), textvariable=self.model, width=10, state='readonly').pack(side='left', padx=5)
        ttk.Label(box, textvariable=self.track_info, wraplength=780).pack(anchor='w', pady=2)
        ref = ttk.Frame(box)
        ref.pack(fill='x', pady=2)
        self.voice_button = ttk.Button(ref, text='등록 음성 WAV 선택', command=self.choose_voice)
        self.voice_button.pack(side='left')
        ttk.Label(ref, textvariable=self.voice).pack(side='left', padx=5)
        dest = ttk.Frame(box)
        dest.pack(fill='x', pady=7)
        ttk.Label(dest, text='결과 폴더').pack(side='left')
        ttk.Entry(dest, textvariable=self.dest).pack(side='left', padx=6, fill='x', expand=True)
        ttk.Button(dest, text='변경', command=self.choose_dest).pack(side='left')
        actions = ttk.Frame(box)
        actions.pack(fill='x', pady=(2,6))
        self.prepare_btn = ttk.Button(actions, text='① 합본 + 자막 생성', command=self.prepare)
        self.review_btn = ttk.Button(actions, text='② 자막 검수', command=self.review)
        self.export_btn = ttk.Button(actions, text='③ 자막 입힌 MP4 저장', command=self.export)
        for btn in (self.prepare_btn, self.review_btn, self.export_btn):
            btn.pack(side='left', padx=(0,5))
        ttk.Button(actions, text='중단', command=self.stop.set).pack(side='left')
        self.play_btn = ttk.Button(actions, text='자막 완성본 재생', command=self.play_output)
        self.play_btn.pack(side='right')
        ttk.Button(actions, text='폴더 열기', command=self.open_output).pack(side='right', padx=4)
        self.progress_view = ProgressView(box)
        self.progress_view.pack(fill='x')
        ttk.Label(box, textvariable=self.status, wraplength=780).pack(anchor='w')
        self.restore_result()
        self.refresh()
        self.set_voice_controls()
        self.after(100, self.poll)

    def set_voice_controls(self):
        self.mic_box.configure(state='normal' if self.mode.get()==MIC else 'disabled')
        self.voice_button.configure(state='normal' if self.mode.get()==VOICE else 'disabled')

    def save(self):
        save_json(self.session_path, dict(paths=[str(p) for p in self.paths], dest=self.dest.get(),
                  mode=self.mode.get(), voice=self.voice.get(), main=self.main_track.get(),
                  mic=self.mic_track.get(), model=self.model.get(), last_output=self.last_output,
                  manual_order=self.manual_order))

    def refresh(self, selected=None):
        self.listing.delete(*self.listing.get_children())
        for i,p in enumerate(self.paths):
            self.listing.insert('', 'end', iid=str(i), values=(i+1,p.name,datetime.fromtimestamp(recording_time(p)).strftime('%Y-%m-%d %H:%M:%S')))
        if selected is not None:
            self.listing.selection_set(str(selected))
            self.listing.see(str(selected))
        self.track_info.set('')
        if self.paths:
            try:
                audios = probe(self.paths[0])['audios']
                self.track_info.set('첫 클립의 오디오  ' + '   '.join(f'{i+1}번 {a.get("tags",{}).get("title","")} ({a["channels"]}채널)' for i,a in enumerate(audios)))
            except Exception as exc:
                self.track_info.set('첫 클립의 트랙 확인 실패 · '+str(exc)[:120])
        self.buttons()
        self.save()

    def buttons(self):
        busy = self.worker is not None
        self.prepare_btn.configure(state='normal' if self.paths and not busy else 'disabled')
        ready = self.last_output and (Path(self.last_output) / 'summary.json').is_file() and not busy
        for btn in (self.review_btn,self.export_btn):
            btn.configure(state='normal' if ready else 'disabled')
        self.play_btn.configure(state='normal' if ready and self.finished_file() else 'disabled')

    def finished_file(self):
        if not self.last_output:return None
        folder = Path(self.last_output)
        video = folder / 'edited.mp4'
        if video.is_file() and read_json(folder / 'summary.json').get('status') == 'complete':
            return video

    def restore_result(self):
        if not self.last_output:return
        summary = read_json(Path(self.last_output) / 'summary.json')
        if self.finished_file():
            self.progress_view.finish('자막 MP4 저장 완료', 'edited.mp4', True)
            self.status.set('지난 작업의 자막 완성본을 재생할 수 있습니다.')
        elif summary.get('status') == 'awaiting_proofread':
            self.progress_view.finish('자막 검수 대기', f'초안 자막 {summary.get("captions", 0)}개')
            self.status.set('자막을 확인하고 ③ 자막 입힌 MP4 저장을 누르세요.')

    def play_output(self):
        video = self.finished_file()
        if video:os.startfile(video)
        else:self.buttons()

    def add(self):
        if self.worker:return
        files = filedialog.askopenfilenames(parent=self, filetypes=FILETYPES, title='시간순으로 이어 붙일 녹화 선택')
        fresh = [p for p in dict.fromkeys(map(Path,files)) if p not in self.paths]
        self.paths.extend(sorted(fresh, key=lambda p:(recording_time(p),p.name.casefold())))
        if not self.manual_order:
            self.paths.sort(key=lambda p:(recording_time(p),p.name.casefold()))
        self.refresh()

    def sort(self):
        if self.worker:return
        self.paths.sort(key=lambda p:(recording_time(p),p.name.casefold()))
        self.manual_order = False
        self.refresh()

    def move(self, step):
        sel = self.listing.selection()
        if self.worker or not sel:return
        i = int(sel[0])
        j = i+step
        if 0 <= j < len(self.paths):
            self.paths[i],self.paths[j] = self.paths[j],self.paths[i]
            self.manual_order = True
            self.refresh(j)

    def remove(self):
        sel = self.listing.selection()
        if self.worker or not sel:return
        self.paths.pop(int(sel[0]))
        if not self.paths:self.manual_order = False
        self.refresh()

    def choose_voice(self):
        value = filedialog.askopenfilename(parent=self, filetypes=[('등록 음성','*.wav')])
        if value:self.voice.set(value)

    def choose_dest(self):
        value = filedialog.askdirectory(parent=self)
        if value:self.dest.set(value)

    def launch(self, fn, stage):
        if self.worker:return
        app = self.tabs.app
        if (app.worker and app.worker.is_alive()) or app.render_active or app.pending_preflight:
            messagebox.showinfo('작업 중', '자동 컷편집 작업을 마친 뒤 시작하세요.', parent=self)
            return
        if self.review_close_callback:self.review_close_callback()
        self.stop.clear()
        self.save()
        self.progress_view.begin(stage)
        def work():
            try:self.events.put(('result', fn()))
            except Cancelled:self.events.put(('cancelled', '작업을 중단했습니다.'))
            except Exception as exc:self.events.put(('error', str(exc) or type(exc).__name__))
        self.worker = threading.Thread(target=work, daemon=True)
        self.tabs.tab(self.tabs.automatic, state='disabled')
        self.buttons()
        self.worker.start()

    def log(self, message):
        self.events.put(('log', message))

    def prepare(self):
        from dataclasses import replace
        from .join_pipeline import prepare
        try:
            cfg = replace(self.cfg, mode='mic' if self.mode.get()==MIC else 'reference',
                          audio_track=int(self.main_track.get())-1, mic_track=int(self.mic_track.get())-1,
                          reference=self.voice.get(), model=self.model.get(), render=True)
            if not self.dest.get().strip():raise ValueError('결과 폴더를 선택하세요.')
        except ValueError as exc:
            messagebox.showerror('설정 확인', str(exc), parent=self)
            return
        files, dest = list(self.paths), self.dest.get()
        self.status.set('클립을 확인하고 있습니다.')
        self.launch(lambda:prepare(files,dest,cfg,self.stop,self.reporter), '클립 정보 확인')

    def review(self):
        from caption_review import open_caption_window
        open_caption_window(self)

    def export(self):
        from pipeline import finalize_review
        if not self.last_output:return
        output = Path(self.last_output)
        cfg = Settings(**read_json(output / 'settings.json')['settings'])
        cfg.render = True
        self.status.set('검수한 자막으로 MP4를 출력합니다.')
        self.launch(lambda:finalize_review(output,cfg,self.stop,self.reporter), '자막 검수 반영 · 출력 장치 준비')

    def poll(self):
        try:
            while True:
                kind,msg = self.events.get_nowait()
                if kind=='log':
                    self.status.set(msg)
                    continue
                if kind=='progress':
                    self.progress_view.update_sample(msg)
                    continue
                self.worker = None
                self.tabs.tab(self.tabs.automatic, state='normal')
                if kind=='result':
                    self.last_output = str(msg)
                    summary = read_json(Path(msg) / 'summary.json')
                    if summary.get('status')=='complete':
                        self.progress_view.finish('자막 MP4 저장 완료', 'edited.mp4', True)
                        self.status.set('MP4 저장 완료 · '+str(Path(msg)/'edited.mp4'))
                    else:
                        self.progress_view.finish('자막 검수 대기', f'초안 자막 {summary["captions"]}개')
                        self.status.set('자막을 확인하고 ③ 자막 입힌 MP4 저장을 누르세요.')
                    self.save()
                else:
                    self.progress_view.finish('작업 중단' if kind=='cancelled' else '작업 실패')
                    self.status.set(msg)
                    if kind=='error':messagebox.showerror('작업을 완료할 수 없습니다', msg, parent=self)
                self.buttons()
        except queue.Empty:pass
        self.after(100, self.poll)

    def open_output(self):
        folder = Path(self.last_output or self.dest.get())
        if folder.is_dir():os.startfile(folder)

    def may_close(self):
        if self.worker:
            self.stop.set()
            self.status.set('작업을 중단하고 있습니다. 중단 후 창을 닫아 주세요.')
            return False
        if self.review_close_callback:self.review_close_callback()
        self.save()
        return True

