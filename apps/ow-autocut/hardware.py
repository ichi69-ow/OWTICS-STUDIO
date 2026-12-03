"""Optional NVIDIA acceleration; all CPU fallback decisions are logged."""
import ctypes
import gc
import importlib.util
import os
from pathlib import Path

_dll_handles=[]
_configured=False

def configure_cuda_paths():
    global _configured
    if _configured:return
    _configured=True
    # Windows CUDA PyTorch wheels include cuBLAS/cuDNN. CTranslate2 must see
    # the same DLLs too; change this process's search path, never system PATH.
    if os.name!='nt':return
    spec=importlib.util.find_spec('torch')
    if not spec or not spec.origin:return
    folder=Path(spec.origin).parent/'lib'
    if folder.is_dir():
        os.environ['PATH']=str(folder)+os.pathsep+os.environ.get('PATH','')
        _dll_handles.append(os.add_dll_directory(str(folder)))

def choose_device(requested='auto',log=lambda s:None):
    if requested=='cpu':return 'cpu'
    configure_cuda_paths()
    try:
        import torch
        if not torch.cuda.is_available():raise RuntimeError('CUDA GPU 또는 CUDA용 PyTorch를 사용할 수 없습니다.')
        torch.zeros(1,device='cuda').sum().item() # verify actual execution
        p=torch.cuda.get_device_properties(0)
        log(f'GPU 감지: {p.name} / VRAM {p.total_memory/1024**3:.1f}GB')
        return 'cuda'
    except (ImportError,OSError,RuntimeError) as exc:
        if requested=='cuda':raise RuntimeError(f'GPU 필수 모드 실패: {exc}') from exc
        log(f'GPU 사용 불가 → CPU: {exc}')
        return 'cpu'

def is_gpu_error(exc):
    message=str(exc).lower()
    return any(s in message for s in ('cuda','cudnn','cublas','out of memory','gpu','nvenc','nvcuda','driver version','cufft'))

def release_gpu():
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():torch.cuda.empty_cache()
    except (ImportError,OSError,RuntimeError):pass

def with_device_retry(fn,requested,log,stage):
    device=choose_device(requested,log)
    log(f'{stage}: {"NVIDIA GPU" if device=="cuda" else "CPU"}')
    try:
        return fn(device)
    except Exception as exc:
        if device!='cuda' or requested!='auto' or not is_gpu_error(exc):raise
        log(f'{stage} GPU 오류 → 이 단계만 CPU로 다시 실행: {exc}')
    # Leave the exception scope before collecting GPU tensors held by traceback.
    release_gpu()
    return fn('cpu')

def whisper_compute_type(device):
    if device=='cpu':return 'int8'
    configure_cuda_paths()
    if os.name=='nt':
        # Fail as a catchable Python error before a lazy C++ kernel load.
        ctypes.WinDLL('cublas64_12.dll')
        ctypes.WinDLL('cudnn64_9.dll')
    import ctranslate2
    supported=ctranslate2.get_supported_compute_types('cuda')
    for kind in ('int8_float16','float16','float32'):
        if kind in supported:return kind
    raise RuntimeError('CUDA 음성 인식 연산 형식이 지원되지 않습니다.')

def diagnostics():
    messages=[]; device=choose_device('auto',messages.append)
    result={'device':device,'messages':messages}
    if device=='cuda':
        try:result['whisper_compute_type']=whisper_compute_type(device)
        except Exception as exc:result['whisper_gpu_error']=str(exc)
    return result
