from pathlib import Path
import shutil,sys
from studio import store as S
qa=S.ROOT/'_qa/fullreview_live';qa.mkdir(parents=True,exist_ok=True)
S.DATA=qa/'data';S.SOURCE=qa/'sources';S.OUTPUT=qa/'output';S.init();S.DEFAULT['youtube_account_dir']=str(qa/'no_account')
for no in range(1,4):
 folder=S.SOURCE/str(no);folder.mkdir(exist_ok=True);S.atomic_json(folder/'post.json',{'no':no,'title':f'검수 시험 {no}','url':f'https://gall.dcinside.com/mgallery/board/view/?id=qa&no={no}'})
 shutil.copy2(S.ROOT/'assets/design/preview.png',folder/'02_body.png')
 pid=S.add_post(folder);video=S.OUTPUT/f'{no}.mp4';shutil.copy2(S.ROOT/'샘플영상.mp4',video);S.execute("UPDATE posts SET status='done',output=?,reviewed=0 WHERE id=?",(str(video),pid))
import app
sys.argv=['app','--no-browser','--port','8877'];app.main()
