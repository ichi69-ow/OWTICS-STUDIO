"""Progress reported by FFmpeg and the speech pipeline, delivered on the Tk UI thread."""
from dataclasses import dataclass
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk

from media import Cancelled


@dataclass(frozen=True)
class Progress:
    stage: str
    done: float = 0
    total: float = 0
    unit: str = 'seconds'
    speed: float = 0


class ProgressLog:
    def __init__(self, log, notify):
        self.log = log
        self.progress = notify

    def __call__(self, message):
        self.log(message)
        count = re.search(r'자막 작성·음성 재검수 (\d+)/(\d+)', message)
        percent = re.search(r'(발화 구간 분석|목소리 비교) (\d+)%', message)
        if count:
            self.progress(Progress('한국어 자막 작성', int(count[1]), int(count[2]), '구간'))
        elif percent:
            self.progress(Progress(percent[1], int(percent[2]), 100, 'percent'))
        elif message.startswith('한국어 자막 모델'):
            self.progress(Progress('한국어 음성 모델 준비'))


def run_timed(args, stop, cwd, log, stage, total, offset=0, length=None):
    """Report output timeline time independently of bitrate. Keep stderr off the pipe."""
    from media import run
    report = getattr(log, 'progress', None)
    if report is None:
        return run(args, stop, cwd=cwd)
    length = total - offset if length is None else length
    report(Progress(stage, offset, total))
    command = [str(args[0]), '-nostats', '-stats_period', '0.5', '-progress', 'pipe:1', *map(str,args[1:])]
    stats = queue.Queue()
    with tempfile.TemporaryFile() as errors:
        proc = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=errors,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        def read_stats():
            try:
                record = {}
                for line in proc.stdout:
                    key, _, value = line.strip().partition(b'=')
                    record[key] = value
                    if key == b'progress':
                        stats.put(record)
                        record = {}
            finally:
                stats.put(None)

        reader = threading.Thread(target=read_stats, daemon=True)
        reader.start()
        last = 0.0
        try:
            while True:
                if stop is not None and stop.is_set():
                    raise Cancelled('사용자가 중단했습니다.')
                try: data = stats.get(timeout=.2)
                except queue.Empty: continue
                if data is None: break
                try:
                    seconds = int(data[b'out_time_us']) / 1_000_000
                except (KeyError, ValueError):
                    continue
                try: speed = float(data.get(b'speed', b'').rstrip(b'x'))
                except ValueError: speed = 0.0
                last = max(last, min(seconds, length))
                report(Progress(stage, offset + last, total, speed=speed if math.isfinite(speed) else 0))
            if proc.wait() != 0:
                errors.seek(0)
                raise RuntimeError(errors.read().decode('utf-8', errors='replace')[-6000:])
            report(Progress(stage, offset + length, total))
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait()
            reader.join()
            proc.stdout.close()


def clock(seconds):
    minutes, sec = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}:{minutes:02}:{sec:02}' if hours else f'{minutes:02}:{sec:02}'


class ProgressView(ttk.Frame):
    def __init__(self, parent, on_play=None):
        super().__init__(parent, padding=(0,6))
        self.heading = tk.StringVar(self, '대기 중')
        self.detail = tk.StringVar(self)
        self.percent = tk.StringVar(self)
        top = ttk.Frame(self)
        top.pack(fill='x')
        ttk.Label(top, textvariable=self.heading, font=('Malgun Gothic',12,'bold')).pack(side='left')
        self.play = ttk.Button(top, text='자막 완성본 재생', command=on_play) if on_play else None
        ttk.Label(top, textvariable=self.percent, font=('Malgun Gothic',12,'bold')).pack(side='right')
        self.bar = ttk.Progressbar(self, maximum=100)
        self.bar.pack(fill='x', pady=4)
        ttk.Label(self,textvariable=self.detail).pack(anchor='w')
        self.started = None
        self.timer = None
        self.spinning = False
        self.sample = None
        self.last_advance = None

    def begin(self, title):
        self._stop()
        self.started = time.monotonic()
        self.sample = None
        if self.play:self.play.pack_forget()
        self.update_sample(Progress(title))
        self.tick()

    def update_sample(self, sample):
        if self.started is None: return
        if self.sample is None or self.sample.stage != sample.stage or self.sample.done != sample.done:
            self.last_advance = time.monotonic()
        self.sample = sample
        self.heading.set(sample.stage)
        if sample.total > 0:
            if self.spinning: self.bar.stop()
            self.spinning = False
            value = max(0, min(100, 100 * sample.done / sample.total))
            self.bar.configure(mode='determinate', value=value)
            self.percent.set(f'{int(value)}%')
        else:
            if not self.spinning:
                self.bar.configure(mode='indeterminate',value=0)
                self.bar.start(18)
                self.spinning = True
            self.percent.set('')
        self.show_details()

    def show_details(self):
        sample = self.sample
        if self.started is None or sample is None:return
        pieces = []
        if sample.total and sample.unit == 'seconds':
            pieces.append(f'영상 {clock(sample.done)} / {clock(sample.total)}')
            stale = time.monotonic() - self.last_advance
            if stale >= 10:
                if sample.stage == '최종 MP4 저장' and sample.done >= sample.total * .99:
                    pieces.append('파일 마무리 중')
                else:
                    pieces.append('최근 진행 갱신 '+clock(stale)+' 전')
            elif sample.speed > 0 and sample.done < sample.total:
                pieces.append(f'이 단계 약 {clock(math.ceil((sample.total-sample.done)/sample.speed))} 남음')
            elif sample.done < sample.total:
                pieces.append('남은 시간 계산 중')
            if stale < 10 and sample.speed > 0:pieces.append(f'{sample.speed:.1f}배속')
        elif sample.total and sample.unit != 'percent':
            pieces.append(f'{int(sample.done)} / {int(sample.total)} {sample.unit}')
        pieces.append('전체 경과 ' + clock(time.monotonic()-self.started))
        self.detail.set('  ·  '.join(pieces))

    def tick(self):
        self.show_details()
        self.timer = self.after(1000, self.tick)

    def _stop(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        self.bar.stop()
        self.spinning = False

    def finish(self, title, detail='', success=False):
        elapsed = time.monotonic()-self.started if self.started is not None else None
        self._stop()
        self.started = None
        self.sample = None
        self.heading.set(title)
        self.percent.set('100%' if success else '')
        self.bar.configure(mode='determinate', value=100 if success else 0)
        if self.play and success:self.play.pack(side='right', padx=6)
        parts = [detail] if detail else []
        if elapsed is not None: parts.append('전체 경과 '+clock(elapsed))
        self.detail.set('  ·  '.join(parts))
