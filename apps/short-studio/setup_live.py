import json
import re
import shutil
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from integrations import authorize
from store import CONFIG, DATA, config

MODEL="https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite"

def main():
    cfg=config();model=DATA/"models"/"yamnet.tflite";model.parent.mkdir(parents=True,exist_ok=True)
    if not model.exists():
        print("웃음 분류 모델 다운로드 중…")
        temp=model.with_suffix(".download")
        with urllib.request.urlopen(MODEL,timeout=90) as response,temp.open("wb") as dst:
            shutil.copyfileobj(response,dst)
        with temp.open("rb") as f:
            if f.read(8)[4:]!=b"TFL3":raise ValueError("모델 파일을 확인해줘.")
        temp.replace(model)
    cfg["audio_detector"]="yamnet"
    url=input("위플랩 위젯 URL (Enter = 현재 값 유지): ").strip()
    if url:
        u=urlsplit(url)
        if u.scheme!="https" or u.hostname not in ("weflab.com","www.weflab.com") or not u.path.startswith("/page/"):
            raise ValueError("위플랩 채팅 페이지 URL이 필요해.")
        cfg["weflab_url"]=url
    cfg["auto_captions"]=input("한국어 자동 자막·대사 제목을 사용할까? 첫 실행 시 모델 다운로드 [Y/n] ").lower()!="n"
    print("유튜브 모드: 0 로컬 저장 / 1 비공개 자동 업로드 / 2 예약 공개 자동 업로드")
    opt=input("모드 번호 [0]: ").strip() or "0"
    cfg["publish_mode"]={"0":"local","1":"private","2":"scheduled"}[opt]
    if opt!="0":
        folder=DATA/"client_secret.json"
        if not folder.exists():
            p=input("Google Cloud 데스크톱 앱 OAuth JSON 파일 경로: ").strip().strip('"')
            shutil.copyfile(Path(p).expanduser(),folder)
        authorize()
        if opt=="2":
            t=input("매일 공개 시각 (한국 시간, 예 18:00): ").strip() or "18:00"
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",t):raise ValueError("HH:MM 형식이 필요해.")
            cfg["schedule_kst"]=t
    temp=CONFIG.with_suffix(".tmp")
    temp.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),"utf-8");temp.chmod(0o600);temp.replace(CONFIG)
    print("저장 완료. OBS → 도구 → 스크립트에서 obs_bridge.lua를 한 번 추가해줘.")

if __name__=="__main__":main()
