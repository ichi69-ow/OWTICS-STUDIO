"""The sole style source is Videos/미드시즌.prproj. Never writes it."""
import base64
import collections
import gzip
import hashlib
import json
import re
import statistics
import struct
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
SOURCE=Path('D:/편집 어시 레퍼런스/미드시즌.prproj')
TICKS=254016000000


def value(node,path,default=''):
    e=node.find(path) if node is not None else None
    return e.text if e is not None and e.text else default


def binary_strings(data):
    """Read length-prefixed UTF-8 strings, retaining offsets for review."""
    out=[]
    for i in range(len(data)-5):
        n=struct.unpack_from('<I',data,i)[0]
        if not 2<=n<=600 or i+4+n>=len(data) or data[i+4+n]!=0:continue
        try:s=data[i+4:i+4+n].decode('utf8')
        except UnicodeDecodeError:continue
        if any(ord(c)<32 and c not in '\n\r\t' for c in s):continue
        if re.search('[가-힣A-Za-z]',s):out.append({'offset':i,'text':s})
    return out


class Midseason:
    def __init__(self):
        raw=SOURCE.read_bytes()
        self.digest=hashlib.sha256(raw).hexdigest()
        self.tree=ET.fromstring(gzip.decompress(raw) if raw[:2]==b'\x1f\x8b' else raw)
        self.ids={e.get('ObjectID') or e.get('ObjectUID'):e for e in self.tree if e.get('ObjectID') or e.get('ObjectUID')}
        self.sequences=[]
        self.rows=[]
        self.evidence=[]
        self.fonts=collections.Counter()
        for seq in self.tree.findall('Sequence'):
            sid=seq.get('ObjectUID');name=value(seq,'Name');rows=[];frame_rect='';fps=Fraction(60)
            for groupref in seq.findall('./TrackGroups/TrackGroup/Second'):
                group=self.ref(groupref)
                if group is None or group.tag not in ['VideoTrackGroup','AudioTrackGroup']:continue
                kind='video' if group.tag=='VideoTrackGroup' else 'audio'
                if kind=='video':
                    frame_rect=value(group,'FrameRect')
                    rate=value(group,'.//FrameRate')
                    if rate:fps=Fraction(TICKS,int(rate))
                for tr in group.findall('.//Tracks/Track'):
                    track=self.ref(tr)
                    if track is None:continue
                    for itemref in track.findall('.//ClipItems/TrackItems/TrackItem'):
                        item=self.ref(itemref)
                        if item is None:continue
                        sub=self.ref(item.find('.//SubClip'))
                        clip=self.ref(sub.find('Clip')) if sub is not None else None
                        source=self.ref(clip.find('.//Source')) if clip is not None else None
                        media=self.ref(source.find('.//Media')) if source is not None else None
                        start=Fraction(int(value(item,'.//TrackItem/Start','0')),TICKS)
                        end=Fraction(int(value(item,'.//TrackItem/End','0')),TICKS)
                        row=dict(sequence_id=sid,sequence=name,kind=kind,track=int(tr.get('Index',0)),
                                 object_id=itemref.get('ObjectRef'),name=value(sub,'Name'),
                                 start=float(start),end=float(end),duration=float(end-start),
                                 source_in=float(Fraction(int(value(clip,'.//InPoint','0')),TICKS)),
                                 source=value(media,'ActualMediaFilePath') or value(media,'FilePath'),effects=[])
                        chain=self.ref(item.find('.//ComponentOwner/Components'))
                        if chain is not None:
                            for link in chain.iter():
                                component=self.ref(link)
                                if component is None:continue
                                match=value(component,'MatchName')
                                if not match:continue
                                row['effects'].append(match)
                                if match not in ['AE.ADBE Text','AE.ADBE Graphic Group','AE.ADBE Geometry2','AE.ADBE Motion']:continue
                                params=[]
                                for pr in component.findall('.//Params/Param'):
                                    param=self.ref(pr)
                                    if param is None:continue
                                    data=dict(id=pr.get('ObjectRef'),name=value(param,'Name'),
                                              start_keyframe=value(param,'StartKeyframe'),keyframes=value(param,'Keyframes'))
                                    blob=param.find('StartKeyframeValue')
                                    if blob is not None and blob.get('Encoding')=='base64':
                                        try:data['strings']=binary_strings(base64.b64decode(blob.text or ''))
                                        except ValueError:data['strings']=[]
                                        for s in data['strings']:
                                            if re.fullmatch('[A-Za-z][A-Za-z0-9_-]{4,70}',s['text']):self.fonts[s['text']]+=1
                                    params.append(data)
                                self.evidence.append(dict(sequence_id=sid,sequence=name,clip_object_id=row['object_id'],
                                                          timeline_seconds=row['start'],component_id=link.get('ObjectRef'),
                                                          effect=match,params=params))
                        rows.append(row)
            v1=[r['duration'] for r in rows if r['kind']=='video' and r['track']==0 and r['duration']>0]
            text_count=sum('AE.ADBE Text' in r['effects'] for r in rows)
            self.sequences.append(dict(id=sid,name=name,fps=str(fps),frame_rect=frame_rect,
                                       end_seconds=max([r['end'] for r in rows],default=0),v1_count=len(v1),
                                       v1_median=statistics.median(v1) if v1 else None,text_clips=text_count,
                                       main=bool(v1) and not re.match(r'^\d{8}-',name)))
            self.rows.extend(rows)
        self.main=[s for s in self.sequences if s['main']]

    def ref(self,node):
        return self.ids.get(node.get('ObjectRef') or node.get('ObjectURef')) if node is not None else None

    def snapshot(self):
        return dict(source=str(SOURCE),sha256=self.digest,sequences=self.sequences,
                    font_string_candidates=self.fonts.most_common(20),
                    limitation='문자열·매개변수는 프로젝트에서 읽은 근거입니다. 픽셀 단위 재현과 전체 폰트 적용 여부는 미확정입니다.')

    def save_evidence(self):
        folder=ROOT/'reference';folder.mkdir(exist_ok=True)
        for name,data in [('profile.json',self.snapshot()),('timeline.json',self.rows),('style_evidence.json',self.evidence)]:
            (folder/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    r=Midseason();r.save_evidence();print(json.dumps(r.snapshot(),ensure_ascii=False,indent=2))
