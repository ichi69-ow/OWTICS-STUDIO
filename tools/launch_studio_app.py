"""Open an installed web app using its existing launcher, without reinstalling it."""
import argparse,json,socket,subprocess,sys,time,webbrowser
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/'local/studio/desktop-launchers.json'

def listening(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=.5):return True
    except OSError:return False

def launch(app_id,check=False):
    item=json.loads(CONFIG.read_text('utf-8'))[app_id]
    command=item['command'];cwd=Path(item['cwd'])
    if not Path(command[0]).is_file() or not cwd.is_dir():raise RuntimeError('실행 파일 위치가 바뀌었습니다. 바로가기를 다시 설정해 주세요.')
    if not Path(command[1]).is_file():raise RuntimeError('프로그램 시작 파일을 찾지 못했습니다.')
    if check:
        print(json.dumps({'app':app_id,'launcher_exists':True,'port_open':listening(item['port']),'cwd':str(cwd)},ensure_ascii=False));return
    if not listening(item['port']):
        logs=ROOT/'local/studio/launcher-logs';logs.mkdir(parents=True,exist_ok=True)
        with (logs/(app_id+'.log')).open('ab') as log:
            subprocess.Popen(command,cwd=cwd,stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+45
        while not listening(item['port']):
            if time.monotonic()>deadline:raise RuntimeError('실행을 완료하지 못했습니다. 스튜디오의 실행 기록을 확인해 주세요.')
            time.sleep(.25)
    webbrowser.open(item['url'])

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('app');parser.add_argument('--check',action='store_true');args=parser.parse_args()
    try:launch(args.app,args.check)
    except Exception as error:
        if sys.stdout is not None:print(str(error),file=sys.stderr)
        if sys.platform=='win32' and not args.check:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(error),'OWTICS-STUDIO 실행 확인',0x10)
        sys.exit(1)
