"""Register existing production images without moving or editing originals."""
import sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'apps/studio-hub'))
import core
count=0
for folder,tags in [('assets/thumbnails','썸네일 원본형태 유지'),('assets/hud','HUD 화살표 오버워치')]:
    for p in (ROOT/folder).rglob('*'):
        if p.is_file() and p.suffix.lower() in core.MEDIA:core.register(p,tags);count+=1
zpath=ROOT/'assets/video-explainers/owtics_insert_cards_png.zip'
if zpath.is_file():
    dest=core.DATA/'imported/explainers';dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        total=0
        for entry in z.infolist():
            if Path(entry.filename).suffix.lower()!='.png':continue
            total+=entry.file_size
            if total>200*1024*1024:raise ValueError('설명 이미지 ZIP이 너무 큽니다.')
            # Flat names prevent archive traversal; preserve original ZIP untouched.
            p=dest/Path(entry.filename.replace('\\','/')).name
            blob=z.read(entry)
            if p.exists() and p.read_bytes()!=blob:raise ValueError('같은 이름의 다른 설명 이미지가 있습니다.')
            p.write_bytes(blob);core.register(p,'설명카드 오버워치 자막보조');count+=1
print(f'Registered {count} asset locations; {len(core.assets())} distinct assets')
