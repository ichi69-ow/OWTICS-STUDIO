"""Download model data only. Does not send source video/audio to any service."""
import json
import os
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.speech'))
os.environ['HF_HOME']=str(ROOT/'.models/hf-cache')
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HUB_DISABLE_XET']='1'
from huggingface_hub import HfApi,snapshot_download

model_name=sys.argv[1] if len(sys.argv)>1 else 'small'
if model_name not in ['small','medium']:raise ValueError('Unsupported local model')
repo='Systran/faster-whisper-'+model_name
revision=HfApi(token=False).model_info(repo).sha
folder=ROOT/'.models'/('whisper-'+model_name)
snapshot_download(repo_id=repo,revision=revision,local_dir=str(folder),token=False,
                  allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.*','preprocessor_config.json'],max_workers=2)
(ROOT/'.models'/('model_source_'+model_name+'.json')).write_text(json.dumps(dict(repository=repo,revision=revision,local_path=str(folder)),indent=2),encoding='utf8')
print('Local speech model ready. No user media uploaded.')
