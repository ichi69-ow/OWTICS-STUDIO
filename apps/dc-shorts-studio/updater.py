"""Offline, hash-verified code updates. User data is never part of a package."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
PROTECTED = {'data', 'output', 'shorts_src', '.합격', '합격', '.venv', '_versions', '_qa', 'backups', '.git'}
ROOT_FILES = {'app.py', 'updater.py', 'version.json', 'requirements.txt', 'bootstrap.ps1', 'setup.ps1',
              'START.cmd', 'REPAIR.cmd', 'UPDATE.cmd', 'ROLLBACK.cmd', '시작.cmd', '숏츠생성기.cmd',
              '다시설치.cmd', '설치.ps1', '처음읽기.md', '업데이트안내.md', '개발구조.md'}
CODE_DIRS = {'studio', 'web', 'assets', 'bin', 'tools'}


def allowed(name):
    p = PurePosixPath(name)
    return bool(name) and '\\' not in name and ':' not in name and not p.is_absolute() and all(
        x not in ('..', '.') for x in p.parts) and p.parts[0] not in PROTECTED and (
        (len(p.parts) == 1 and name in ROOT_FILES) or (len(p.parts) > 1 and p.parts[0] in CODE_DIRS))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_stopped():
    # A fixed local port is also used by START; never replace a running backend.
    try:
        with urllib.request.urlopen('http://127.0.0.1:8766/api/state', timeout=2) as response:
            info = json.load(response)
    except Exception:
        return
    if info.get('app_id') == 'dc-shorts-studio':
        raise ValueError('먼저 화면에서 작업을 멈추고 왼쪽 프로그램 종료를 누르세요. 그다음 다시 실행하세요.')


def atomic_copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + '.update-tmp')
    shutil.copy2(source, tmp)
    os.replace(tmp, dest)


def restore(root, backup):
    record = json.loads((backup / 'record.json').read_text(encoding='utf-8'))
    for name in reversed(record['files']):
        if not allowed(name):
            raise ValueError('복구 목록의 경로를 확인하세요.')
        dest = root / name
        old = backup / 'code' / name
        if old.is_file():
            atomic_copy(old, dest)
        elif name in record['new_files']:
            dest.unlink(missing_ok=True)
    # A rollback restores code only: never rewind work done after the update.


def _install(package, root=ROOT, check_running=True):
    root = Path(root).resolve()
    if check_running:
        ensure_stopped()
    if not (root / 'app.py').is_file():
        raise ValueError('기존 숏츠생성기 폴더의 UPDATE.cmd를 실행하세요.')
    scratch = root / 'data' / 'tmp'
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='shorts_update_', dir=scratch) as temp:
        stage = Path(temp)
        with zipfile.ZipFile(package) as z:
            candidates = [n for n in z.namelist() if n == 'update-manifest.json' or n.endswith('/update-manifest.json')]
            if len(candidates) != 1:
                raise ValueError('업데이트용 목록이 없습니다. 새 전체 설치본 또는 업데이트 압축을 선택하세요.')
            manifest_name = candidates[0]
            prefix = manifest_name[:-len('update-manifest.json')]
            manifest = json.loads(z.read(manifest_name))
            if manifest.get('app_id') != 'dc-shorts-studio' or manifest.get('format') != 1:
                raise ValueError('숏츠생성기 업데이트 파일이 아닙니다.')
            files = manifest.get('files', {})
            if not files or len(files) > 3000 or any(not allowed(n) for n in files):
                raise ValueError('업데이트 대상 경로가 올바르지 않습니다.')
            if not {'app.py', 'studio/store.py', 'web/index.html', 'version.json'} <= files.keys():
                raise ValueError('업데이트에 필수 파일이 빠졌습니다.')
            for name, expected in files.items():
                member = prefix + name
                entries = [i for i in z.infolist() if i.filename == member]
                if len(entries) != 1 or entries[0].file_size > 200 * 1024**2:
                    raise ValueError('중복 파일 또는 잘못된 크기의 업데이트입니다.')
                dest = stage / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(member))
                if digest(dest) != expected:
                    raise ValueError('압축 파일 검증에 실패했습니다. 다시 받아주세요: ' + name)
        version = json.loads((stage / 'version.json').read_text(encoding='utf-8'))
        if version.get('version') != manifest.get('version'):
            raise ValueError('버전 정보가 일치하지 않습니다.')
        # Parse all Python before replacing anything, without importing app code.
        for name in files:
            if name.endswith('.py'):
                compile((stage / name).read_text(encoding='utf-8-sig'), name, 'exec')
        changed = [name for name in files if not (root/name).is_file() or digest(root/name) != files[name]]
        if not changed:return manifest['version']
        backup = root / 'backups' / (time.strftime('%Y%m%d_%H%M%S') + '_' + str(time.time_ns() % 1000000))
        backup.mkdir(parents=True)
        record = {'version':manifest['version'], 'files':changed, 'new_files':[]}
        for name in changed:
            old = root / name
            if old.is_file():
                target = backup / 'code' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, target)
            else:
                record['new_files'].append(name)
        db = root / 'data/studio.sqlite3'
        if db.exists():
            with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(backup / 'studio.sqlite3')) as target:
                source.backup(target)
        for name in ['settings.json', 'secrets.json']:
            old = root / 'data' / name
            if old.exists():
                private = backup / 'private';private.mkdir(exist_ok=True)
                shutil.copy2(old, private / name)
        (backup / 'record.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        try:
            for name in changed:
                atomic_copy(stage / name, root / name)
        except BaseException:
            restore(root, backup)
            raise
        (backup / 'installed.ok').write_text(manifest['version'], encoding='utf-8')
        (root / 'data').mkdir(exist_ok=True)
        (root / 'data/last-update.json').write_text(json.dumps({'version':manifest['version'], 'backup':backup.name}), encoding='utf-8')
        return manifest['version']


def _rollback(root=ROOT, check_running=True):
    root = Path(root).resolve()
    if check_running:
        ensure_stopped()
    choices = sorted((root / 'backups').glob('*/installed.ok'), reverse=True)
    if not choices:
        raise ValueError('되돌릴 업데이트가 없습니다.')
    backup = choices[0].parent
    restore(root, backup)
    (backup / 'installed.ok').rename(backup / 'rolled-back.ok')
    return backup.name


def update_operation(operation,root):
    root=Path(root);data=root/'data';data.mkdir(exist_ok=True)
    # Check first: a running capture must never be interrupted by an update.
    ensure_stopped()
    marker=data/'updating.lock'
    with marker.open('x',encoding='utf-8')as f:f.write('updating')
    try:return operation()
    finally:
        marker.unlink(missing_ok=True)
        (data/'maintenance.flag').unlink(missing_ok=True)

def install(package,root=ROOT,check_running=True):
    if not check_running:return _install(package,root,False)
    return update_operation(lambda:_install(package,root,False),root)

def rollback(root=ROOT,check_running=True):
    if not check_running:return _rollback(root,False)
    return update_operation(lambda:_rollback(root,False),root)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('package', nargs='?')
    parser.add_argument('--rollback', action='store_true')
    args = parser.parse_args()
    try:
        if args.rollback:
            result = rollback();print('이전 프로그램으로 복구했습니다. 원본·영상·작업 기록은 유지됩니다: ' + result)
        else:
            ensure_stopped()
            package = args.package
            if not package:
                import tkinter as tk
                from tkinter.filedialog import askopenfilename
                window = tk.Tk();window.withdraw()
                package = askopenfilename(title='숏츠생성기 업데이트 ZIP 선택', filetypes=[('ZIP', '*.zip')])
                window.destroy()
            if not package:
                print('업데이트를 취소했습니다.');return
            result = install(package);print('업데이트 완료: ' + result + '\nSTART.cmd를 실행하세요. 필요한 구성요소는 자동 확인합니다.')
    except Exception as e:
        print('업데이트를 완료하지 못했습니다: ' + str(e));raise SystemExit(1)


if __name__ == '__main__':
    main()
