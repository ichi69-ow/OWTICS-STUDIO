"""Small, deterministic helpers for the video job queue."""
import os
from pathlib import Path

def video_key(path):
    return os.path.normcase(os.path.abspath(str(Path(path).resolve())))

def normalize_videos(paths):
    result=[];seen=set()
    for path in paths:
        resolved=str(Path(path).resolve());key=video_key(resolved)
        if key not in seen:
            result.append(resolved);seen.add(key)
    return result

def append_unique(queue,paths):
    seen={video_key(path) for path in queue};added=[]
    for path in paths:
        resolved=str(Path(path).resolve());key=video_key(resolved)
        if key not in seen:
            queue.append(resolved);added.append(resolved);seen.add(key)
    return added

def same_video(first,second):
    return video_key(first)==video_key(second)


def open_video_queue(app):
    """Show and safely edit pending video jobs without disturbing the active job."""
    import tkinter as tk
    from tkinter import ttk, messagebox
    from pathlib import Path

    if not app.video_queue:
        messagebox.showinfo('영상 대기열','대기 중인 영상이 없습니다.',parent=app);return
    window=tk.Toplevel(app);window.title('영상 대기열');window.geometry('820x430');window.minsize(620,320)
    window.transient(app)
    body=ttk.Frame(window,padding=16);body.pack(fill='both',expand=True)
    ttk.Label(body,text='대기 중인 영상',font=('Malgun Gothic',14,'bold')).pack(anchor='w')
    active=bool(app.current_job_source and app.video_queue and same_video(app.current_job_source,app.video_queue[0]))
    ttk.Label(body,text=('현재 작업 중인 첫 영상은 이동/삭제할 수 없습니다.' if active else '선택한 영상을 위아래로 옮기거나 대기열에서 뺄 수 있습니다.')).pack(anchor='w',pady=(4,10))
    area=ttk.Frame(body);area.pack(fill='both',expand=True)
    listing=tk.Listbox(area,selectmode=tk.SINGLE,font=('Malgun Gothic',10),height=12,exportselection=False)
    scroll=ttk.Scrollbar(area,orient='vertical',command=listing.yview);listing.configure(yscrollcommand=scroll.set)
    listing.pack(side='left',fill='both',expand=True);scroll.pack(side='right',fill='y')
    status=ttk.Label(body,text='');status.pack(anchor='w',pady=(8,2))
    controls=ttk.Frame(body);controls.pack(fill='x',pady=(8,0))
    def refresh(select=0):
        listing.delete(0,'end')
        for i,path in enumerate(app.video_queue):
            marker='▶ 현재 작업  ' if active and i==0 else f'{i+1:02d}  '
            listing.insert('end',marker+Path(path).name+'  —  '+str(Path(path).parent))
        if app.video_queue:
            select=max(0,min(len(app.video_queue)-1,select));listing.selection_set(select);listing.see(select)
        status.configure(text=f'{len(app.video_queue)}편 대기 중')
    def selected():
        selection=listing.curselection();return selection[0] if selection else None
    def move(delta):
        index=selected()
        if index is None:return
        floor=1 if active else 0;target=max(floor,min(len(app.video_queue)-1,index+delta))
        if target==index:return
        app.video_queue[index],app.video_queue[target]=app.video_queue[target],app.video_queue[index]
        app.save_session();refresh(target)
    def remove():
        index=selected()
        if index is None:return
        if active and index==0:
            status.configure(text='현재 작업 중인 영상은 대기열에서 뺄 수 없습니다.');return
        if not messagebox.askyesno('대기열에서 제거',f'{Path(app.video_queue[index]).name}을(를) 대기열에서 뺄까요?',parent=window):return
        app.video_queue.pop(index)
        if app.video_queue and not active:
            app.source.set(app.video_queue[0]);app.last_source_dir=str(Path(app.video_queue[0]).parent)
            app.update_source_info(app.video_queue[0])
        app.save_session();refresh(min(index,len(app.video_queue)-1) if app.video_queue else 0)
    ttk.Button(controls,text='위로',command=lambda:move(-1)).pack(side='left')
    ttk.Button(controls,text='아래로',command=lambda:move(1)).pack(side='left',padx=6)
    ttk.Button(controls,text='선택 영상 제거',command=remove).pack(side='left',padx=(14,0))
    ttk.Button(controls,text='닫기',command=window.destroy).pack(side='right')
    listing.bind('<Double-Button-1>',lambda _event:None)
    refresh();window.grab_set()
