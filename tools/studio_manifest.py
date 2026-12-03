"""Export a Midseason edit plan to the hub without approving or uploading it."""
import argparse,json,sys
from pathlib import Path
from fractions import Fraction
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'apps/studio-hub'))
import core
def convert(plan,work,revision):
    rate=Fraction(plan['fps']);rows=[];cursor=0
    for c in plan['clips']:
        if not c.get('keep'):continue
        frames=int(c['frames']);path=c.get('path')
        if frames<=0:raise ValueError('잘못된 컷 길이')
        if path:
            aid=core.register(path,'미드시즌 원본')
            start=int(c['source_frame'])
            rows.append(dict(asset_id=aid,group_id=c.get('editorial_group')or c['id'],in_frame=cursor,out_frame=cursor+frames,source_in=start,source_out=start+frames))
        cursor+=frames
    return dict(schema=1,work_id=work,revision=revision,fps=[rate.numerator,rate.denominator],style_profile_id=plan.get('profile_id'),placements=rows)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('plan',type=Path);p.add_argument('--work',required=True);p.add_argument('--revision',type=int,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--mp4',type=Path);a=p.parse_args()
    body=convert(json.loads(a.plan.read_text('utf-8-sig')),a.work,a.revision)
    if a.mp4:body.update(output_path=str(a.mp4.resolve()),output_hash=core.digest(a.mp4))
    core.manifest(body,False);core.atomic(a.output,body);print('초안 사용 이력 저장 완료. 검수·업로드 승인은 하지 않았습니다.')
