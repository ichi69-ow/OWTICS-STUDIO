import copy
import json
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from fractions import Fraction
from pathlib import Path
from reference import ROOT,SOURCE,Midseason
from engine import atomic_json,profile_info,from_reference,new_video,kept,split,preview_window,srt,save,load,validate,fps,SIZES
from video import image_at,draw,render,suggest,font_file
from speech import transcribe,available as speech_available
from PIL import Image,ImageTk

EXPORTS=ROOT/'exports';EXPORTS.mkdir(exist_ok=True)
SESSION=EXPORTS/'최근작업.json'


class Studio(tk.Tk):
    def __init__(self):
        super().__init__();self.title('미드시즌 스튜디오 · 1.1');self.geometry('1340x900');self.minsize(1120,800)
        if (ROOT/'studio.ico').exists():self.iconbitmap(str(ROOT/'studio.ico'))
        self.configure(bg='#101824');style=ttk.Style(self);style.theme_use('clam')
        style.configure('.',font=('맑은 고딕',10),background='#192536',foreground='#e6eefb')
        style.configure('TButton',padding=(10,7));style.configure('TEntry',fieldbackground='#2a3b52',foreground='white',insertcolor='white')
        style.configure('TCombobox',foreground='#132033');style.configure('TNotebook.Tab',background='#263b55',foreground='white',padding=(10,7))
        style.map('TNotebook.Tab',background=[('selected','#2769ac')])
        style.configure('Treeview',background='#172536',fieldbackground='#172536',foreground='#e6eefb',rowheight=28)
        style.map('Treeview',background=[('selected','#2865a5')])
        self.ref=Midseason();self.ref.save_evidence();self.plan=None;self.input_path=None;self.history=[];self.future=[]
        self.busy=False;self.closing=False;self.cancel=threading.Event();self.events=queue.Queue();self.controls=[]
        self.profile=tk.StringVar(value=self.ref.main[0]['name']);self.start=tk.StringVar(value='30');self.length=tk.StringVar(value='30')
        self.position=tk.DoubleVar(value=0);self.size=tk.StringVar(value=next(iter(SIZES)))
        self.seek_text=tk.StringVar(value='0')
        self.caption_size=tk.StringVar(value='40');self.caption_y=tk.StringVar(value='0.80');self.color=tk.StringVar(value='white')
        self.db=tk.StringVar(value='-38');self.minimum=tk.StringVar(value='0.6');self.padding=tk.StringVar(value='0.12')
        self.status=tk.StringVar(value='미드시즌 프로젝트 하나만 사용합니다.');self.clock=tk.StringVar();self.font_status=tk.StringVar()
        top=ttk.Frame(self,padding=(18,12));top.pack(fill='x')
        ttk.Label(top,text='미드시즌 스튜디오',font=('맑은 고딕',23,'bold')).pack(side='left')
        ttk.Button(top,text='초안 열기',command=self.open).pack(side='right',padx=6)
        ttk.Button(top,text='내 영상 불러오기',command=self.import_video).pack(side='right',padx=6)
        bar=ttk.Frame(self,padding=(18,0,18,12));bar.pack(fill='x')
        ttk.Label(bar,text='미드시즌 안의 편집 기준').pack(side='left')
        self.profile_box=ttk.Combobox(bar,textvariable=self.profile,values=[s['name'] for s in self.ref.main],state='readonly',width=20)
        self.profile_box.pack(side='left',padx=12);self.profile_box.bind('<<ComboboxSelected>>',self.profile_changed)
        ttk.Label(bar,text='레퍼런스: 미드시즌.prproj 하나 · 원본 파일 보존',foreground='#9cb9db').pack(side='left')
        bottom=ttk.Frame(self,padding=(18,9));bottom.pack(side='bottom',fill='x')
        self.progress=ttk.Progressbar(bottom,maximum=100,length=150);self.progress.pack(side='right')
        ttk.Label(bottom,textvariable=self.status,wraplength=980).pack(side='left',fill='x',expand=True)
        body=ttk.Frame(self,padding=(18,0,18,0));body.pack(fill='both',expand=True)
        right=ttk.Frame(body,width=350);right.pack(side='right',fill='y',padx=(16,0));right.pack_propagate(False)
        left=ttk.Frame(body);left.pack(side='left',fill='both',expand=True)
        self.canvas=tk.Canvas(left,height=210,bg='#080e17',highlightthickness=0);self.canvas.pack(fill='x')
        self.canvas.create_text(400,105,text='미드시즌의 컷과 읽힌 자막으로 시작합니다',fill='#a8bed9',font=('맑은 고딕',13))
        ttk.Label(left,text='컷·자막 재구성 미리보기 / 확대·이미지·프리미어 효과·음성 믹스는 미적용',foreground='#efca8c').pack(anchor='w',pady=6)
        self.slider=ttk.Scale(left,from_=0,to=30,variable=self.position,command=self.clock_changed);self.slider.pack(fill='x')
        seekbar=ttk.Frame(left);seekbar.pack(fill='x',pady=3)
        ttk.Label(seekbar,textvariable=self.clock).pack(side='left')
        ttk.Button(seekbar,text='초 위치로 이동',command=self.seek).pack(side='right')
        ttk.Entry(seekbar,textvariable=self.seek_text,width=10).pack(side='right',padx=6)
        actions=ttk.Frame(left);actions.pack(fill='x',pady=6)
        for label,fn in [('화면 확인',self.preview),('빠른 재생',self.quick_play),('현재 위치에서 나누기',self.split),('되돌리기',self.undo),('다시 실행',self.redo)]:
            ttk.Button(actions,text=label,command=fn).pack(side='left',padx=(0,6))
        self.table=ttk.Treeview(left,columns=('keep','out','duration','caption','state'),show='headings',height=5)
        for key,label,width in [('keep','유지',45),('out','출력 위치',95),('duration','길이',75),('caption','영상 / 자막',300),('state','상태',140)]:
            self.table.heading(key,text=label);self.table.column(key,width=width,minwidth=35)
        self.table.pack(fill='both',expand=True);self.table.bind('<<TreeviewSelect>>',self.selected)
        self.table.bind('<Double-1>',lambda e:self.toggle());self.table.tag_configure('quiet',foreground='#ffd17c');self.table.tag_configure('off',foreground='#7b8da6')
        foot=ttk.Frame(left);foot.pack(fill='x',pady=8)
        ttk.Button(foot,text='선택 컷 유지 / 제외',command=self.toggle).pack(side='left')
        ttk.Button(foot,text='선택 컷 원본 다시 연결',command=self.relink).pack(side='left',padx=6)
        tabs=ttk.Notebook(right);tabs.pack(fill='both',expand=True)
        area=ttk.Frame(tabs,padding=12);captions=ttk.Frame(tabs,padding=12);evidence=ttk.Frame(tabs,padding=12);speech_tab=ttk.Frame(tabs,padding=12)
        tabs.add(area,text='구간/출력');tabs.add(captions,text='자막/무음');tabs.add(speech_tab,text='AI 자막');tabs.add(evidence,text='근거')
        ttk.Label(area,text='편집할 구간',font=('맑은 고딕',13,'bold')).pack(anchor='w')
        for label,var in [('시작 (초)',self.start),('길이 (최대 600초)',self.length)]:
            ttk.Label(area,text=label).pack(anchor='w',pady=(8,3));ttk.Entry(area,textvariable=var).pack(fill='x')
        ttk.Button(area,text='이 구간 가져오기',command=self.build).pack(fill='x',pady=10)
        ttk.Button(area,text='미드시즌 레퍼런스 구간으로 돌아가기',command=self.reference_mode).pack(fill='x',pady=4)
        ttk.Label(area,text='출력 크기').pack(anchor='w',pady=(18,4))
        box=ttk.Combobox(area,textvariable=self.size,values=list(SIZES),state='readonly');box.pack(fill='x');box.bind('<<ComboboxSelected>>',lambda e:self.persist())
        ttk.Button(area,text='편집 초안 저장',command=self.save).pack(fill='x',pady=(16,4))
        ttk.Button(area,text='자막 SRT 저장',command=self.save_srt).pack(fill='x',pady=4)
        ttk.Button(area,text='MP4 출력하고 재생',command=self.export).pack(fill='x',pady=4)
        ttk.Button(area,text='결과 폴더 열기',command=lambda:os.startfile(EXPORTS)).pack(fill='x',pady=4)
        self.cancel_button=ttk.Button(area,text='진행 중 작업 취소',command=self.cancel.set);self.cancel_button.pack(fill='x',pady=10)
        ttk.Label(area,text='최대 10분 구간. 긴 원본도 일부를 지정해\n편집할 수 있습니다. 원본 첫 음성만 사용.').pack(anchor='w',pady=6)
        ttk.Label(captions,text='선택 컷 자막',font=('맑은 고딕',13,'bold')).pack(anchor='w')
        self.caption=tk.Text(captions,height=5,wrap='word',bg='#293d56',fg='white',insertbackground='white',font=('맑은 고딕',11))
        self.caption.pack(fill='x',pady=8)
        ttk.Label(captions,textvariable=self.font_status,wraplength=310).pack(anchor='w')
        line=ttk.Frame(captions);line.pack(fill='x',pady=8)
        for label,var in [('크기 (1080p 기준)',self.caption_size),('세로 위치 (0~1)',self.caption_y)]:
            cell=ttk.Frame(line);cell.pack(side='left',fill='x',expand=True,padx=(0,6));ttk.Label(cell,text=label).pack(anchor='w');ttk.Entry(cell,textvariable=var,width=12).pack(fill='x')
        ttk.Combobox(captions,textvariable=self.color,values=['white','yellow'],state='readonly').pack(fill='x')
        ttk.Button(captions,text='자막 적용',command=self.apply_caption).pack(fill='x',pady=8)
        ttk.Label(captions,text='크기·위치·색상은 수동 조정값입니다.\n읽힌 문구·폰트 후보와 원본 효과는 구분합니다.').pack(anchor='w')
        ttk.Separator(captions).pack(fill='x',pady=12)
        ttk.Label(captions,text='낮은 음량 후보',font=('맑은 고딕',12,'bold')).pack(anchor='w')
        for label,var in [('dBFS 기준',self.db),('최소 길이 / 초',self.minimum),('앞뒤 여유 / 초',self.padding)]:
            row=ttk.Frame(captions);row.pack(fill='x',pady=3);ttk.Label(row,text=label,width=17).pack(side='left');ttk.Entry(row,textvariable=var,width=10).pack(side='right')
        ttk.Button(captions,text='후보 분석 (자동 삭제 안 함)',command=self.analyze).pack(fill='x',pady=6)
        ttk.Button(captions,text='분석한 후보만 제외',command=self.apply_quiet).pack(fill='x')
        ttk.Label(speech_tab,text='한국어 자막 초안',font=('맑은 고딕',13,'bold')).pack(anchor='w')
        ttk.Label(speech_tab,text='새로 불러온 본인 영상에서 사용합니다.\n영상·음성은 외부로 보내지 않고\n이 PC에서 처리합니다.',wraplength=310).pack(anchor='w',pady=12)
        ttk.Label(speech_tab,text='로컬 모델 준비 완료' if speech_available() else '로컬 모델 준비 필요',foreground='#9fc8ef').pack(anchor='w')
        ttk.Button(speech_tab,text='새 영상의 한국어 받아쓰기',command=self.transcribe).pack(fill='x',pady=16)
        ttk.Label(speech_tab,text='· 유지 중인 컷만 받아씁니다.\n· 미드시즌의 자막 길이 통계를 참고해\n  초안 문구를 나눕니다.\n· 기존 수동 자막은 새 초안으로 바뀌며\n  되돌리기로 복원할 수 있습니다.\n· 오인식과 시간 오차를 검토한 뒤\n  자막 탭에서 수정하세요.\n· 미드시즌 원본 자막은 이 기능으로\n  자동 덮어쓰지 않습니다.',wraplength=310).pack(anchor='w',pady=10)
        self.evidence=tk.Text(evidence,wrap='word',bg='#172536',fg='#dce8f8',font=('맑은 고딕',10),relief='flat')
        self.evidence.pack(fill='both',expand=True)
        self.protocol('WM_DELETE_WINDOW',self.close);self.timer=self.after(100,self.poll)
        try:
            if SESSION.exists():self.adopt(load(SESSION,self.ref))
            else:self.build()
        except Exception as exc:self.build();self.status.set('이전 초안 확인 필요: '+str(exc))
        self.show_evidence()

    def pid(self):return next(s['id'] for s in self.ref.main if s['name']==self.profile.get())

    def show_evidence(self):
        info=profile_info(self.ref,self.pid());font=info['font_candidates'][0][0] if info['font_candidates'] else ''
        file,sub=font_file(font);self.font_status.set('레퍼런스 폰트 후보: '+font+('\n미설치 → 맑은 고딕 대체' if sub else '\n설치된 폰트 사용'))
        lines=[str(SOURCE),'SHA-256: '+self.ref.digest[:16]+'…','',f"시퀀스: {info['name']}",f"화면: {info['frame_rect']} / {info['fps']}fps",f"V1 컷: {info['v1_count']} / 중앙값 {info['v1_median']:.3f}초",f"텍스트 포함 클립: {info['text_clips']}",'','폰트 문자열 후보:']
        lines.extend(f'{name}: {count}회' for name,count in info['font_candidates'])
        lines+=['','읽힌 실제 자막 예시:']
        for texts in list(info['captions'].values())[:8]:lines.extend('· '+t for t in texts)
        lines+=['','벡터 그룹 위치 후보 (텍스트 최종 위치와 다름):']+[f'{point}: {count}회' for point,count in info['group_position_candidates'][:4]]
        lines+=['','컷 중앙값은 관측값입니다. 새 영상의 컷을 이 길이로 강제하지 않습니다. 폰트 크기/색상/애니메이션 전체를 정확히 복원했다고 표시하지 않습니다.']
        self.evidence.configure(state='normal');self.evidence.delete('1.0','end');self.evidence.insert('1.0','\n'.join(lines));self.evidence.configure(state='disabled')

    def remember(self):
        self.history.append(copy.deepcopy(self.plan));self.history=self.history[-40:];self.future.clear()

    def build(self):
        if self.busy:return
        try:
            self.archive()
            self.plan=new_video(self.ref,self.pid(),self.input_path,self.start.get(),self.length.get()) if self.input_path else from_reference(self.ref,self.pid(),self.start.get(),self.length.get())
            self.plan['size']=list(SIZES[self.size.get()]);self.history.clear();self.future.clear();self.refresh();self.persist()
        except Exception as exc:messagebox.showerror('구간 확인',str(exc))

    def reference_mode(self):
        if self.busy:return
        self.input_path=None;self.build()

    def profile_changed(self,event=None):
        if self.busy:return
        self.show_evidence()
        if self.plan:
            self.remember();self.plan['profile_id']=self.pid();self.plan['profile_name']=self.profile.get()
            info=profile_info(self.ref,self.pid());self.plan['subtitle_font']=info['font_candidates'][0][0] if info['font_candidates'] else '';self.persist()
        self.status.set('기준을 바꿨습니다. 컷을 새로 가져오려면 구간 가져오기를 누르세요.')

    def import_video(self):
        if self.busy:return
        path=filedialog.askopenfilename(initialdir=Path.home()/'Videos',title='편집할 본인 영상',filetypes=[('동영상','*.mp4 *.mkv *.mov *.avi *.webm *.m4v')])
        if path:
            pid=self.pid()
            self.worker(lambda:('adopt',new_video(self.ref,pid,path,0,30)))

    def adopt(self,p):
        self.archive();self.plan=p;self.input_path=p.get('input_path');self.profile.set(p['profile_name'])
        self.size.set(next((k for k,v in SIZES.items() if list(v)==p['size']),next(iter(SIZES))))
        self.caption_size.set(str(p['caption_size']));self.caption_y.set(str(p['caption_y']));self.color.set(p['caption_color'])
        first=p['clips'][0]
        self.start.set(str((first['source_frame'] if self.input_path else first.get('reference_frame',0))/float(fps(p))))
        self.length.set(str(sum(c['frames'] for c in p['clips'])/float(fps(p))))
        self.history.clear();self.future.clear();self.position.set(0);self.show_evidence();self.refresh();self.persist()

    def refresh(self):
        selected=self.table.selection();self.table.delete(*self.table.get_children())
        if not self.plan:return
        out={c['id']:c for c in kept(self.plan)};rate=float(fps(self.plan))
        for c in self.plan['clips']:
            tag='off' if not c['keep'] else 'quiet' if c.get('quiet') else ''
            location=f"{out[c['id']]['output_frame']/rate:.3f}초" if c['id'] in out else '제외'
            label=c['caption'].replace('\n',' ')[:45] or (Path(c['path']).name if c['path'] else '빈 구간')
            self.table.insert('','end',iid=c['id'],values=('●' if c['keep'] else '—',location,f"{c['frames']/rate:.3f}초",label,c['blocked'] or ('낮은 음량 후보' if c.get('quiet') else '받아쓰기 초안' if c.get('asr_draft') else '확인 가능')),tags=(tag,) if tag else ())
        if selected and self.table.exists(selected[0]):self.table.selection_set(selected[0])
        duration=sum(c['frames'] for c in kept(self.plan))/rate;self.slider.configure(to=max(.001,duration-1/rate));self.position.set(min(self.position.get(),max(0,duration-1/rate)));self.clock_changed()
        self.status.set(f"미드시즌 / {self.profile.get()} · {len(kept(self.plan))}컷 · 출력 {duration:.3f}초 · 연결 필요 {sum(bool(c['blocked']) for c in kept(self.plan))}컷")

    def clock_changed(self,*args):
        duration=sum(c['frames'] for c in kept(self.plan))/float(fps(self.plan)) if self.plan else 0
        self.clock.set(f'현재 {self.position.get():.3f}초 / 출력 {duration:.3f}초')

    def seek(self):
        if self.busy or not self.plan:return
        try:
            value=float(self.seek_text.get());total=sum(c['frames'] for c in kept(self.plan))/float(fps(self.plan))
            if not 0<=value<total:raise ValueError('출력 구간 안의 초 위치를 입력하세요.')
            self.position.set(round(value*float(fps(self.plan)))/float(fps(self.plan)));self.clock_changed();self.preview()
        except (ValueError,OverflowError) as exc:self.status.set(str(exc))

    def selected(self,event=None):
        if not self.plan or not self.table.selection():return
        c=next(c for c in self.plan['clips'] if c['id']==self.table.selection()[0]);self.caption.delete('1.0','end');self.caption.insert('1.0',c['caption'])
        output=next((x for x in kept(self.plan) if x['id']==c['id']),None)
        if output:self.position.set(output['output_frame']/float(fps(self.plan)));self.clock_changed()

    def toggle(self):
        if self.busy or not self.plan or not self.table.selection():return
        self.remember()
        for c in self.plan['clips']:
            if c['id'] in self.table.selection():c['keep']=not c['keep']
        self.refresh();self.persist()

    def split(self):
        if self.busy or not self.plan:return
        try:p=split(self.plan,round(self.position.get()*float(fps(self.plan))));self.remember();self.plan=p;self.refresh();self.persist()
        except Exception as exc:self.status.set(str(exc))

    def undo(self):
        if not self.busy and self.history:self.future.append(copy.deepcopy(self.plan));self.plan=self.history.pop();self.sync_controls();self.refresh();self.persist()

    def redo(self):
        if not self.busy and self.future:self.history.append(copy.deepcopy(self.plan));self.plan=self.future.pop();self.sync_controls();self.refresh();self.persist()

    def sync_controls(self):
        self.profile.set(self.plan['profile_name'])
        self.size.set(next(k for k,v in SIZES.items() if list(v)==self.plan['size']))
        self.caption_size.set(str(self.plan['caption_size']));self.caption_y.set(str(self.plan['caption_y']));self.color.set(self.plan['caption_color']);self.show_evidence()

    def apply_caption(self):
        if self.busy or not self.plan or not self.table.selection():return
        try:
            size=float(self.caption_size.get());y=float(self.caption_y.get());text=self.caption.get('1.0','end-1c')
            if not 12<=size<=140 or not .1<=y<=.95 or len(text)>600:raise ValueError('크기 12~140, 위치 0.1~0.95, 자막 600자 범위입니다.')
            self.remember();self.plan.update(caption_size=size,caption_y=y,caption_color=self.color.get())
            for c in self.plan['clips']:
                if c['id'] in self.table.selection():c['caption']=text
            self.refresh();self.persist();self.preview()
        except Exception as exc:messagebox.showerror('자막 확인',str(exc))

    def relink(self):
        if self.busy or not self.plan or not self.table.selection():return
        c=next(c for c in self.plan['clips'] if c['id']==self.table.selection()[0])
        path=filedialog.askopenfilename(title='실제 원본 동영상 선택',filetypes=[('영상','*.mp4 *.mov *.mkv *.avi *.webm')])
        if path:
            self.remember();c['path']=path
            if c['blocked']=='원본을 다시 연결하세요.':c['blocked']=None
            self.refresh();self.persist()

    def analyze(self):
        if self.busy or not self.plan:return
        try:db=float(self.db.get());minimum=float(self.minimum.get());padding=float(self.padding.get())
        except ValueError:messagebox.showerror('분석 기준','숫자로 입력하세요.');return
        p=copy.deepcopy(self.plan)
        self.worker(lambda:('suggest',suggest(p,self.ref,db,minimum,padding,lambda x:self.events.put(('progress',x)),self.cancel.is_set)))

    def apply_quiet(self):
        if self.busy or not self.plan:return
        self.remember()
        for c in self.plan['clips']:
            if c.get('quiet'):c['keep']=False
        self.refresh();self.persist()

    def transcribe(self):
        if self.busy or not self.plan:return
        if not self.plan.get('input_path'):
            self.status.set('먼저 내 영상 불러오기로 새 본인 영상을 선택하세요. 미드시즌 원본 자막은 보존합니다.');return
        p=copy.deepcopy(self.plan)
        self.worker(lambda:('asr',transcribe(p,self.ref,lambda x:self.events.put(('progress',x)),self.cancel.is_set)))

    def preview(self):
        if self.busy or not self.plan:return
        frame=round(self.position.get()*float(fps(self.plan)))
        c=next((c for c in kept(self.plan) if c['output_frame']<=frame<c['output_frame']+c['frames']),None)
        if not c:return
        if c['blocked']:self.status.set(c['blocked']);return
        p=copy.deepcopy(self.plan);t=float(Fraction(c['source_frame']+frame-c['output_frame'],1)/fps(p))
        self.worker(lambda:('image',draw(image_at(c['path'],t) if c['path'] else Image.new('RGB',p['size']),p,c['caption'])))

    def quick_play(self):
        if self.busy or not self.plan:return
        try:p=preview_window(self.plan,round(self.position.get()*float(fps(self.plan))),round(30*float(fps(self.plan))))
        except ValueError as exc:self.status.set(str(exc));return
        path=EXPORTS/'previews'/(str(time.time_ns())+'.mp4')
        def task():
            receipt=render(p,path,self.ref,lambda x:self.events.put(('progress',x)),self.cancel.is_set)
            return ('export',(str(path),receipt))
        self.worker(task)

    def persist(self):
        if self.plan:self.plan['size']=list(SIZES[self.size.get()]);atomic_json(SESSION,self.plan)

    def archive(self):
        if self.plan:atomic_json(EXPORTS/'history'/(str(time.time_ns())+'.json'),self.plan)

    def save(self):
        if self.busy or not self.plan:return
        path=filedialog.asksaveasfilename(initialdir=EXPORTS,initialfile='미드시즌_초안.json',defaultextension='.json')
        if path:
            try:self.persist();save(path,self.plan,self.ref);self.status.set('초안 저장 완료')
            except Exception as exc:messagebox.showerror('저장 확인',str(exc))

    def open(self):
        if self.busy:return
        path=filedialog.askopenfilename(initialdir=EXPORTS,filetypes=[('초안','*.json')])
        if path:
            try:self.adopt(load(path,self.ref))
            except Exception as exc:messagebox.showerror('초안 확인',str(exc))

    def save_srt(self):
        if self.busy or not self.plan:return
        path=filedialog.asksaveasfilename(initialdir=EXPORTS,initialfile='미드시즌_자막.srt',defaultextension='.srt')
        if path:
            try:
                if Path(path).suffix.lower()!='.srt':raise ValueError('.srt로 저장하세요.')
                Path(path).write_text(srt(self.plan),encoding='utf-8-sig');self.status.set('SRT 저장 완료')
            except Exception as exc:messagebox.showerror('자막 저장',str(exc))

    def export(self):
        if self.busy or not self.plan:return
        path=filedialog.asksaveasfilename(initialdir=EXPORTS,initialfile=time.strftime('미드시즌_%Y%m%d_%H%M%S.mp4'),defaultextension='.mp4')
        if not path:return
        if any(Path(path).with_suffix(s).exists() for s in ['.json','.srt','.receipt.json']):messagebox.showerror('이름 확인','이미 같은 이름의 결과가 있습니다.');return
        self.persist();p=copy.deepcopy(self.plan)
        def task():
            result=render(p,path,self.ref,lambda x:self.events.put(('progress',x)),self.cancel.is_set)
            save(Path(path).with_suffix('.json'),p,self.ref);Path(path).with_suffix('.srt').write_text(srt(p),encoding='utf-8-sig')
            return ('export',(path,result))
        self.worker(task)

    def set_busy(self,busy):
        self.busy=busy
        if busy:
            self.controls=[]
            def visit(parent):
                for w in parent.winfo_children():
                    if isinstance(w,(ttk.Button,ttk.Combobox,ttk.Entry)) and w is not self.cancel_button:self.controls.append((w,str(w.cget('state'))));w.configure(state='disabled')
                    visit(w)
            visit(self);self.caption.configure(state='disabled');self.slider.configure(state='disabled')
        else:
            for w,state in self.controls:w.configure(state=state)
            self.caption.configure(state='normal');self.slider.configure(state='normal')

    def worker(self,fn):
        if self.busy:return
        self.set_busy(True);self.cancel.clear();self.progress['value']=0;self.status.set('처리 중…')
        def run():
            try:self.events.put(('done',fn()))
            except Exception as exc:self.events.put(('error',str(exc)))
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        try:
            while True:
                kind,payload=self.events.get_nowait()
                if kind=='progress':self.progress['value']=payload*100
                elif kind=='error':self.set_busy(False);self.status.set(payload)
                elif kind=='done':
                    self.set_busy(False);action,data=payload
                    if action=='adopt':self.adopt(data)
                    elif action=='suggest':self.remember();self.plan=data;self.refresh();self.persist();self.status.set('후보 표시 완료. 아직 컷을 삭제하지 않았습니다.')
                    elif action=='asr':self.remember();self.plan=data;self.refresh();self.persist();self.status.set('한국어 자막 초안 생성 완료. 오인식과 타이밍을 확인하고 수정하세요.')
                    elif action=='image':
                        data.thumbnail((max(320,self.canvas.winfo_width()),210));self.photo=ImageTk.PhotoImage(data);self.canvas.delete('all');self.canvas.create_image(self.canvas.winfo_width()//2,105,image=self.photo)
                        self.status.set('미리보기 표시 완료')
                    elif action=='export':
                        path,result=data;self.status.set(f"출력 완료 · {result['seconds']:.3f}초 · "+path)
                        if not self.closing:
                            try:os.startfile(path)
                            except OSError:pass
        except queue.Empty:pass
        if self.closing and not self.busy:self.persist();self.destroy();return
        self.timer=self.after(100,self.poll)

    def close(self):
        if self.busy:self.closing=True;self.cancel.set();self.status.set('취소·정리 후 닫습니다.');return
        self.persist();self.after_cancel(self.timer);self.destroy()


if __name__=='__main__':Studio().mainloop()
