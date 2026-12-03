import tempfile,json
from pathlib import Path
from studio import store as S,batch as B,trash as T
qa=S.ROOT/'_qa/fullreview';qa.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=qa)as t:
 S.DATA=Path(t)/'data';S.SOURCE=Path(t)/'sources';S.OUTPUT=Path(t)/'output';S.init()
 ids=[]
 for no in range(1,205):
  folder=S.SOURCE/str(no);folder.mkdir();S.atomic_json(folder/'post.json',{'no':no,'title':f'영상 {no}','url':f'https://gall.dcinside.com/mgallery/board/view/?id=qa&no={no}'})
  pid=S.add_post(folder);file=S.OUTPUT/(str(no)+'.mp4');file.write_bytes(str(no).encode());S.execute("UPDATE posts SET status='done',output=? WHERE id=?",(str(file),pid));ids.append(pid)
 assert B.neighbor(ids[99],{'status':'done'},1)['id']==ids[100]
 assert B.neighbor(ids[100],{'status':'done'},-1)['id']==ids[99]
 assert B.neighbor(ids[0],{'status':'done'},-1)['id']is None
 assert B.neighbor(ids[-1],{'status':'done'},1)['id']is None
 T.delete(ids[100]);assert not(S.OUTPUT/'101.mp4').exists()
 assert (S.SOURCE/'101/post.json').exists()
 assert B.neighbor(ids[99],{'status':'done'},1)['id']==ids[101]
 assert B.listing('posts',{'status':'deleted'})['total']==1
 T.restore(ids[100]);assert(S.OUTPUT/'101.mp4').read_bytes()==b'101'
 assert B.neighbor(ids[99],{'status':'done'},1)['id']==ids[100]
 print(json.dumps({'navigation_across_100_rows':'PASS','first_last_boundaries':'PASS','recoverable_video_delete':'PASS','original_preserved':'PASS','restore':'PASS','trash_excluded_from_review':'PASS'}))
