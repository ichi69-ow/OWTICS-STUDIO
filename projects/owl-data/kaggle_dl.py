# -*- coding: utf-8 -*-
import urllib.request, pathlib, zipfile, csv, sys
sys.stdout.reconfigure(encoding='utf-8')
tok = (pathlib.Path.home() / ".kaggle" / "token.txt").read_text().strip()
OUT = pathlib.Path(__file__).resolve().parent
DEST = OUT/"statslab"; DEST.mkdir(parents=True, exist_ok=True)
zp = OUT/"owl_statslab.zip"
url = "https://www.kaggle.com/api/v1/datasets/download/sherrytp/overwatch-league-stats-lab"
req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
print("다운로드 중...")
with urllib.request.urlopen(req, timeout=180) as r, open(zp,"wb") as f:
    f.write(r.read())
print("zip 크기:", zp.stat().st_size, "bytes")
with zipfile.ZipFile(zp) as z:
    names = z.namelist()
    print("압축 내 파일:", len(names))
    z.extractall(DEST)
print("\n=== 파일별 스키마 ===")
for p in sorted(DEST.rglob("*")):
    if p.is_file():
        rel = p.relative_to(DEST)
        if p.suffix.lower()==".csv":
            try:
                with open(p, encoding="utf-8", errors="replace") as fp:
                    rd = csv.reader(fp); hdr = next(rd, [])
                    n = sum(1 for _ in rd)
                print(f"[{rel}] {n}행 × {len(hdr)}열")
                print("   컬럼:", hdr[:30])
            except Exception as e:
                print(f"[{rel}] CSV 읽기 오류 {e}")
        else:
            print(f"[{rel}] {p.stat().st_size} bytes (non-csv)")
print("done")
