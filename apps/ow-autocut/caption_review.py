"""Subtitle review window and proofreading controls."""
import json
import os
import time
import wave
from fractions import Fraction
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox
from core import save_json
from caption_history import capture_version,list_versions,restore_version

def open_caption_window(self,suspect_only=False):
    if not self.last_output:return
    if self.review_window and self.review_window.winfo_exists():
        self.review_filter.set(suspect_only);self.review_window.lift();return
    output=Path(self.last_output);srt=output/'captions.srt'
    if not srt.is_file():messagebox.showerror('자막 검수','검수할 captions.srt 파일이 없습니다.');return
    try:
        capture_version(srt,'검수 시작')
        from core import read_srt,write_srt,srt_time,normalize_proper_name_endings
        rows=read_srt(srt)
        glossary_path=output/'glossary_used.json'
        glossary=json.loads(glossary_path.read_text(encoding='utf-8')) if glossary_path.is_file() else {}
        settings_path=output/'settings.json'
        if settings_path.is_file():glossary['_source_context']=Path(json.loads(settings_path.read_text(encoding='utf-8'))['path']).stem
        for i,row in enumerate(rows):
            context=' '.join(r['text'] for r in rows[max(0,i-3):i+4])
            row['text']=normalize_proper_name_endings(row['text'],glossary,context)
        state=json.loads((output/'timeline.json').read_text(encoding='utf-8'))
        risks=json.loads((output/'proofread_indices.json').read_text(encoding='utf-8')) if (output/'proofread_indices.json').is_file() else []
    except Exception as exc:messagebox.showerror('자막 검수',str(exc));return
    risk_map={int(item['caption_index'])-1:item.get('findings',[]) for item in risks}
    win=tk.Toplevel(self);self.review_window=win;self.review_filter=tk.BooleanVar(value=suspect_only)
    win.title('자막 오탈자 검수');win.geometry('1380x820');win.minsize(1040,700);win.configure(bg='#10151e')
    root=ttk.Frame(win,padding=14);root.pack(fill='both',expand=True)
    heading=ttk.Frame(root);heading.pack(fill='x')
    ttk.Label(heading,text='자막 오탈자 검수',font=('Malgun Gothic',16,'bold')).pack(side='left')
    ttk.Button(heading,text='검수 기록·되돌리기',command=lambda:open_history()).pack(side='right',padx=(8,0))
    count_label=ttk.Label(heading,text=f'총 {len(rows)}줄 · 의심 표시 {len(risk_map)}줄');count_label.pack(side='right')
    body=ttk.Frame(root);body.pack(fill='both',expand=True,pady=(10,8))
    left=ttk.Frame(body);left.pack(side='left',fill='y')
    ttk.Checkbutton(left,text='의심 표시만 보기',variable=self.review_filter,command=lambda:refresh_list()).pack(anchor='w',pady=(0,6))
    ttk.Label(left,text='드래그로 여러 줄 선택 후 삭제').pack(anchor='w',pady=(0,5))
    list_holder=ttk.Frame(left);list_holder.pack(fill='both',expand=True)
    listing=tk.Listbox(list_holder,width=68,height=31,selectmode=tk.EXTENDED,bg='#121b27',fg='#eaf0f7',selectbackground='#af6624',font=('Malgun Gothic',10),activestyle='none',exportselection=False)
    list_scroll=ttk.Scrollbar(list_holder,orient='vertical',command=listing.yview)
    list_xscroll=ttk.Scrollbar(list_holder,orient='horizontal',command=listing.xview)
    listing.configure(yscrollcommand=list_scroll.set,xscrollcommand=list_xscroll.set)
    listing.grid(row=0,column=0,sticky='nsew');list_scroll.grid(row=0,column=1,sticky='ns');list_xscroll.grid(row=1,column=0,sticky='ew')
    list_holder.rowconfigure(0,weight=1);list_holder.columnconfigure(0,weight=1)
    right=ttk.Frame(body);right.pack(side='left',fill='both',expand=True,padx=(14,0))
    time_label=ttk.Label(right,text='자막을 선택하세요.',font=('Malgun Gothic',11,'bold'));time_label.pack(anchor='w')
    reason_label=ttk.Label(right,text='',wraplength=720,justify='left');reason_label.pack(anchor='w',pady=(5,8))
    editor=tk.Text(right,height=8,wrap='word',bg='#172231',fg='#f0f4f8',insertbackground='white',font=('Malgun Gothic',13),relief='flat',padx=12,pady=12)
    editor.pack(fill='x')
    editor.tag_configure('suspect',background='#69491f',foreground='#fff2c8',underline=True)
    controls=ttk.Frame(right);controls.pack(fill='x',pady=(8,14))
    ttk.Button(controls,text='발화 듣기',command=lambda:play_current()).pack(side='left')
    ttk.Button(controls,text='선택 자막 삭제',command=lambda:delete_selected()).pack(side='left',padx=(8,0))
    ttk.Button(controls,text='이전 자막',command=lambda:move(-1)).pack(side='right',padx=4)
    ttk.Button(controls,text='다음 자막',command=lambda:move(1)).pack(side='right',padx=4)
    bulk=ttk.LabelFrame(right,text='같은 오탈자 한꺼번에 바꾸기',padding=9);bulk.pack(fill='x',pady=(0,12))
    old_var=tk.StringVar();new_var=tk.StringVar()
    ttk.Label(bulk,text='찾기').grid(row=0,column=0,sticky='w');ttk.Entry(bulk,textvariable=old_var,width=20).grid(row=0,column=1,sticky='ew',padx=5)
    ttk.Label(bulk,text='바꾸기').grid(row=0,column=2,sticky='w');ttk.Entry(bulk,textvariable=new_var,width=20).grid(row=0,column=3,sticky='ew',padx=5)
    bulk.grid_columnconfigure(1,weight=1);bulk.grid_columnconfigure(3,weight=1)
    bulk_status=ttk.Label(bulk,text='현재 작업의 모든 자막에서 같은 글자를 찾아 바꿉니다.');bulk_status.grid(row=1,column=0,columnspan=4,sticky='w',pady=(6,0))
    undo_button=ttk.Button(bulk,text='일괄 수정 되돌리기',state='disabled');undo_button.grid(row=0,column=4,padx=(10,0))
    all_button=ttk.Button(bulk,text='모두 바꾸기');all_button.grid(row=0,column=5,padx=(6,0))
    footer=ttk.Frame(root);footer.pack(fill='x')
    progress_label=ttk.Label(footer,text='');progress_label.pack(side='left')
    ttk.Button(footer,text='저장하고 닫기',command=lambda:close_window()).pack(side='right')
    ttk.Button(footer,text='모두 저장',command=lambda:save_all()).pack(side='right',padx=8)
    display_indices=[];current_index=None;last_saved_text='';bulk_undo=None;autosave_after=None

    def save_current():
        nonlocal current_index,last_saved_text,bulk_undo
        if current_index is None:return
        value=' '.join(editor.get('1.0','end-1c').split())
        if value!=last_saved_text:
            rows[current_index]['text']=value;bulk_undo=None;undo_button.configure(state='disabled')
            last_saved_text=value
    def save_all():
        nonlocal autosave_after
        if autosave_after is not None:
            try:win.after_cancel(autosave_after)
            except tk.TclError:pass
            autosave_after=None
        save_current();write_srt(srt,rows)
        capture_version(srt,'검수 저장')
        progress_label.configure(text=f'{len(rows)}줄 저장됨 · 의심 줄 {len(risk_map)}개')
        refresh_list(current_index)
    def autosave_current():
        nonlocal autosave_after
        autosave_after=None;save_current();write_srt(srt,rows)
        progress_label.configure(text='자막 자동 저장됨 · '+srt.name)
    def schedule_autosave(_event=None):
        nonlocal autosave_after
        if autosave_after is not None:
            try:win.after_cancel(autosave_after)
            except tk.TclError:pass
        autosave_after=win.after(700,autosave_current)
    def set_current(index):
        nonlocal current_index,last_saved_text
        if index is None or not 0<=index<len(rows):return
        save_current();current_index=index;last_saved_text=rows[index]['text']
        caption=rows[index];source_time=map_source_time(caption['start'])
        source_label=('원본 '+srt_time(source_time) if source_time is not None else '원본 시각 정보 없음')
        time_label.configure(text=f'자막 {index+1}/{len(rows)} · 편집 {srt_time(caption["start"])}–{srt_time(caption["end"])} · {source_label}')
        findings=risk_map.get(index,[])
        reason_label.configure(text='\n'.join((f'헷갈릴 수 있는 단어: {f.get("suspect")}' if f.get('suspect') else '확인 필요: 문장 전체')+
            f' — {f.get("reason","")}' +(f' / 비교: {f.get("alternative","")[:160]}' if f.get('alternative') else '') for f in findings))
        editor.delete('1.0','end');editor.insert('1.0',caption['text']);editor.tag_remove('suspect','1.0','end')
        for finding in findings:
            token=finding.get('suspect','')
            if token:
                pos='1.0'
                while True:
                    found=editor.search(token,pos,stopindex='end')
                    if not found:break
                    finish=f'{found}+{len(token)}c';editor.tag_add('suspect',found,finish);pos=finish
        if findings:editor.tag_raise('suspect')
        progress_label.configure(text=f'의심 표시 {len(findings)}개 · 클릭하거나 이전/다음으로 이동')
    def refresh_list(select_index=None):
        nonlocal display_indices
        display_indices=[i for i in range(len(rows)) if not self.review_filter.get() or i in risk_map]
        listing.delete(0,'end')
        for visible_index,i in enumerate(display_indices):
            caption=rows[i];mark='⚠ ' if i in risk_map else '   '
            text=f'{mark}{i+1:04d}  {srt_time(caption["start"])}  {caption["text"]}'
            listing.insert('end',text)
            if i in risk_map:listing.itemconfigure(visible_index,foreground='#ffd37b')
        if not display_indices:
            current_index=None;editor.delete('1.0','end');time_label.configure(text='표시할 자막이 없습니다.');return
        target=select_index if select_index in display_indices else display_indices[0]
        visible=display_indices.index(target);listing.selection_clear(0,'end');listing.selection_set(visible);listing.see(visible)
        set_current(target)
    def on_select(_event=None):
        selection=listing.curselection()
        if len(selection)>1:
            progress_label.configure(text=f'{len(selection)}개 선택됨 · 선택 자막 삭제 가능')
        elif selection and selection[0]<len(display_indices):set_current(display_indices[selection[0]])
    def delete_selected():
        nonlocal current_index,bulk_undo,last_saved_text
        selected=listing.curselection()
        if not selected:return
        save_current()
        remove=sorted({display_indices[pos] for pos in selected if pos<len(display_indices)})
        if not remove:return
        count=len(remove)
        if not messagebox.askyesno('자막 삭제',f'선택한 자막 {count}개를 삭제할까요?\n삭제 즉시 captions.srt에도 저장됩니다.',parent=win):return
        remove_set=set(remove)
        new_rows=[row for i,row in enumerate(rows) if i not in remove_set]
        new_risks={i-sum(deleted<i for deleted in remove):findings
                   for i,findings in risk_map.items() if i not in remove_set}
        rows[:]=new_rows;risk_map.clear();risk_map.update(new_risks)
        current_index=None;bulk_undo=None;undo_button.configure(state='disabled')
        write_srt(srt,rows)
        save_json(output/'proofread_indices.json',[
            dict(caption_index=i+1,findings=findings) for i,findings in sorted(risk_map.items())])
        capture_version(srt,'자막 삭제')
        count_label.configure(text=f'총 {len(rows)}줄 · 의심 표시 {len(risk_map)}줄')
        progress_label.configure(text=f'자막 {count}개 삭제됨 · SRT에 저장됨')
        refresh_list(min(remove[0],len(rows)-1) if rows else None)
    def move(direction):
        save_current()
        if current_index is None or not display_indices:return
        pos=display_indices.index(current_index) if current_index in display_indices else 0
        pos=max(0,min(len(display_indices)-1,pos+direction));listing.selection_clear(0,'end');listing.selection_set(pos);listing.see(pos);set_current(display_indices[pos])
    def map_source_time(output_time):
        fps=float(Fraction(state['meta']['fps']))
        for clip in state['clips']:
            a,b=clip['start']/fps,clip['end']/fps
            if a<=output_time<b:return clip['source_in']/fps+output_time-a
        return None
    def play_current():
        if current_index is None:return
        save_current();source_time=map_source_time(rows[current_index]['start'])
        audio=output/'source_audio.wav'
        if source_time is None or not audio.is_file():
            messagebox.showerror('발화 듣기','원본 오디오를 찾지 못했습니다.',parent=win);return
        try:
            with wave.open(str(audio),'rb') as reader:
                params=reader.getparams();start=max(0,int((source_time-1.5)*params.framerate))
                count=min(8*params.framerate,reader.getnframes()-start)
                reader.setpos(start);frames=reader.readframes(max(0,count))
            preview=Path(self.session_path).parent/f'proofread_preview_{time.time_ns()}.wav'
            with wave.open(str(preview),'wb') as writer:
                writer.setnchannels(params.nchannels);writer.setsampwidth(params.sampwidth);writer.setframerate(params.framerate);writer.writeframes(frames)
            os.startfile(preview)
        except Exception as exc:messagebox.showerror('발화 듣기',str(exc),parent=win)
    def bulk_replace():
        nonlocal bulk_undo,last_saved_text
        save_current();old=old_var.get();new=new_var.get()
        if not old or old==new:
            bulk_status.configure(text='찾을 말과 다른 바꿀 말을 입력하세요.');return
        count=sum(row['text'].count(old) for row in rows)
        if not count:
            bulk_status.configure(text=f'“{old}”을 포함한 자막이 없습니다.');return
        bulk_undo=[row['text'] for row in rows]
        for row in rows:row['text']=row['text'].replace(old,new)
        if current_index is not None:
            editor.delete('1.0','end');editor.insert('1.0',rows[current_index]['text']);last_saved_text=rows[current_index]['text']
        write_srt(srt,rows);capture_version(srt,'일괄 수정');undo_button.configure(state='normal')
        bulk_status.configure(text=f'{count}곳을 “{old}” → “{new}”로 바꿔 저장했습니다.')
        refresh_list(current_index)
    def undo_bulk():
        nonlocal bulk_undo,last_saved_text
        if bulk_undo is None:return
        for i,value in enumerate(bulk_undo):rows[i]['text']=value
        bulk_undo=None;undo_button.configure(state='disabled')
        if current_index is not None:
            editor.delete('1.0','end');editor.insert('1.0',rows[current_index]['text']);last_saved_text=rows[current_index]['text']
        write_srt(srt,rows);capture_version(srt,'일괄 수정 되돌림');refresh_list(current_index);bulk_status.configure(text='마지막 일괄 수정 전으로 되돌렸습니다.')
    def open_history():
        save_all();versions=list_versions(srt)
        history=tk.Toplevel(win);history.title('자막 검수 기록');history.geometry('720x440');history.minsize(560,320);history.transient(win)
        frame=ttk.Frame(history,padding=14);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='저장한 자막 버전',font=('Malgun Gothic',13,'bold')).pack(anchor='w')
        ttk.Label(frame,text='최대 40개 저장본을 이 영상 결과 폴더에 보관합니다.').pack(anchor='w',pady=(3,9))
        listing=tk.Listbox(frame,selectmode=tk.SINGLE,font=('Malgun Gothic',10),exportselection=False)
        scrollbar=ttk.Scrollbar(frame,orient='vertical',command=listing.yview);listing.configure(yscrollcommand=scrollbar.set)
        listing.pack(side='left',fill='both',expand=True);scrollbar.pack(side='right',fill='y')
        for item in versions:
            listing.insert('end',f'{item.get("saved_at","")} · {item.get("reason","")} · {item.get("captions",0)}줄')
        actions=ttk.Frame(frame);actions.pack(fill='x',side='bottom',pady=(10,0))
        def restore_selected():
            selection=listing.curselection()
            if not selection:return
            item=versions[selection[0]]
            if not messagebox.askyesno('자막 버전 복구','선택한 저장본으로 바꿀까요? 현재 자막도 복구 직전 버전으로 남습니다.',parent=history):return
            try:restore_version(srt,item)
            except Exception as exc:messagebox.showerror('복구 실패',str(exc),parent=history);return
            keep_filter=self.review_filter.get()
            history.destroy();self.review_window=None;self.review_save_callback=None;self.review_close_callback=None
            win.destroy();self.after(120,lambda:open_caption_window(self,keep_filter))
        ttk.Button(actions,text='선택 버전으로 복구',command=restore_selected).pack(side='right')
        ttk.Button(actions,text='닫기',command=history.destroy).pack(side='right',padx=8)
        if versions:listing.selection_set(0)
        history.grab_set()
    def close_window():
        save_all();self.review_window=None;self.review_save_callback=None;self.review_close_callback=None;win.destroy()
    listing.bind('<<ListboxSelect>>',on_select);listing.bind('<Delete>',lambda _event:delete_selected())
    editor.bind('<KeyRelease>',schedule_autosave);win.bind('<Control-s>',lambda _event:save_all())
    all_button.configure(command=bulk_replace);undo_button.configure(command=undo_bulk)
    self.review_save_callback=save_all;self.review_close_callback=close_window
    win.protocol('WM_DELETE_WINDOW',close_window)
    refresh_list()
    win.transient(self);win.lift()
