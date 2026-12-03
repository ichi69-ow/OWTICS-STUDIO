import tkinter
import torch
import open_clip
import faster_whisper
from transformers import WavLMForXVector
from media import binary, run

print('FFmpeg:',binary('ffmpeg'))
print('FFprobe:',binary('ffprobe'))
filters=run([binary('ffmpeg'),'-hide_banner','-filters']).decode('utf-8',errors='replace')
if ' ass ' not in filters: raise RuntimeError('FFmpeg build must include libass for captions.')
print('Dependencies OK. Model weights download at first run.')

from hardware import diagnostics
print(diagnostics())
