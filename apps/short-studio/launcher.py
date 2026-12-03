"""Windows entry point. Keep the demo environment independent of live dependencies."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import venv
import webbrowser

ROOT=Path(__file__).resolve().parent
URL="http://127.0.0.1:8765/"
def ffmpeg_tools():
    if all(shutil.which(name) for name in ("ffmpeg","ffprobe")):return
    local=Path(os.environ["LOCALAPPDATA"])
    def located():
        roots=[local/"Microsoft/WinGet/Packages",Path(os.environ["ProgramFiles"])/"WinGet/Packages"]
        for base in roots:
            for p in base.glob("Gyan.FFmpeg*/**/ffprobe.exe"):
                if (p.parent/"ffmpeg.exe").exists():
                    os.environ["PATH"]=str(p.parent)+os.pathsep+os.environ["PATH"]
                    return True
        return False
    if located():return
    if shutil.which("winget"):
        subprocess.run(["winget","install","--id","Gyan.FFmpeg","-e","--source","winget",
                        "--accept-package-agreements","--accept-source-agreements"],check=False)
        if located():return
    raise RuntimeError("FFmpeg와 ffprobe를 PATH에 설치하고 START.cmd를 다시 실행해줘.")

def main():
    mode=sys.argv[1] if len(sys.argv)>1 else "start"
    if mode!="connect":
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(URL+"api/state",timeout=1) as r:
                existing=json.load(r)
            if "clips" in existing:
                if mode=="start":webbrowser.open(URL)
                return
        except (OSError,ValueError):pass
    ffmpeg_tools()
    vpy=ROOT/".venv/Scripts/python.exe"
    if mode=="connect":
        if not vpy.exists():venv.EnvBuilder(with_pip=True).create(ROOT/".venv")
        for args in (["-m","pip","install","-r","requirements-live.txt"],["-m","playwright","install","chromium"],["setup_live.py"]):
            subprocess.run([str(vpy),*args],cwd=ROOT,check=True)
        if input("Windows 로그인 때 자동 시작할까? [y/N] ").lower()=="y":
            startup=Path(os.environ["APPDATA"])/"Microsoft/Windows/Start Menu/Programs/Startup"
            # Use a Unicode shortcut so paths with non-ASCII characters survive login.
            script=("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:STUDIO_LINK);"
                    "$s.TargetPath=$env:STUDIO_BOOT;$s.Arguments='background';"
                    "$s.WorkingDirectory=$env:STUDIO_ROOT;$s.WindowStyle=7;$s.Save()")
            env=dict(os.environ,STUDIO_LINK=str(startup/"Short Studio.lnk"),STUDIO_BOOT=str(ROOT/"bootstrap.cmd"),STUDIO_ROOT=str(ROOT))
            subprocess.run(["powershell.exe","-NoProfile","-Command",script],env=env,check=True)
        print("실행 중인 편집기 콘솔은 닫고 START.cmd를 다시 열어줘.")
    else:
        python=str(vpy) if vpy.exists() else sys.executable
        args = [python, "app.py"]
        if mode == "background":
            args.append("--no-browser")
        subprocess.run(args, cwd=ROOT, check=True)

if __name__=="__main__":
    try:main()
    except (OSError,RuntimeError,subprocess.SubprocessError) as e:sys.exit(str(e))
