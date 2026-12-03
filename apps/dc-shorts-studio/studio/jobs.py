import csv
import json
import os
import random
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import store as S
from . import media as M
from . import crawler as C


def feedback():
    posts=S.rows('SELECT * FROM posts WHERE sha1 IS NOT NULL')
    paths={}
    for root in [S.OUTPUT,S.ROOT/'.합격',S.ROOT/'합격']:
        if root.exists():
            for p in root.rglob('*.mp4'):
                try:paths[M.sha(p)]=p
                except OSError:pass
    for post in posts:
        p=paths.get(post['sha1'])
        if p:
            passed=any(x in ('.합격','합격') for x in p.relative_to(S.ROOT).parts)
            renamed=p.name!=Path(post['output']).name
            title=p.stem
            prefix=M.safe_name(post['id'])+'_'
            if title.startswith(prefix):title=title[len(prefix):]
            S.execute('''UPDATE posts SET output=?,status='done',title=?,rating=COALESCE(?,rating),
                bgm_rating=COALESCE(?,bgm_rating),updated=? WHERE id=?''',
                      (str(p),title if renamed else post['title'],5 if passed or renamed else None,
                       5 if passed else None,S.now(),post['id']))
        elif post['status']=='done':
            S.execute("UPDATE posts SET status='rejected',error='완성 파일이 삭제되거나 다른 위치로 이동됐습니다.',updated=? WHERE id=?",(S.now(),post['id']))
    export_ratings()


def export_ratings():
    with (S.OUTPUT/'_ratings.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['제목','점수','메모','파일'])
        for r in S.rows('SELECT * FROM posts WHERE output IS NOT NULL'):
            writer.writerow([r['title'],r['rating'],r['note'],r['output']])


from .worker import Manager

MANAGER=Manager()
