"""Premiere XMP markers from existing Short Studio candidates; never re-encode."""
import base64,datetime,json,math,os,struct,uuid
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
XMP=bytes.fromhex('be7acfcb97a942e89c71999491e3afac')
R='http://www.w3.org/1999/02/22-rdf-syntax-ns#';D='http://ns.adobe.com/xmp/1.0/DynamicMedia/';X='adobe:ns:meta/'
TRACK='OBS 방송제작 · 하이라이트'
for prefix,uri in [('x',X),('rdf',R),('xmpDM',D)]:ET.register_namespace(prefix,uri)
def tag(ns,name):return '{'+ns+'}'+name
def boxes(f):
 size=os.fstat(f.fileno()).st_size;offset=0
 while offset<size:
  f.seek(offset);raw=f.read(8)
  if len(raw)!=8:raise ValueError('MP4 헤더가 잘렸습니다.')
  n,kind=struct.unpack('>I4s',raw);head=8;zero=n==0
  if n==1:
   raw=f.read(8)
   if len(raw)!=8:raise ValueError('MP4 확장 헤더가 잘렸습니다.')
   n=struct.unpack('>Q',raw)[0];head=16
  if zero:n=size-offset
  if n<head or offset+n>size:raise ValueError('완료되지 않았거나 손상된 MP4입니다.')
  yield offset,n,head,kind,zero
  offset+=n
def packet(markers,fps,previous=None):
 rate=Fraction(str(fps))
 if rate<=0:raise ValueError('잘못된 프레임 속도입니다.')
 try:root=ET.fromstring(previous)if previous else ET.Element(tag(X,'xmpmeta'))
 except ET.ParseError as e:raise ValueError('기존 XMP를 읽지 못해 원본을 변경하지 않았습니다.')from e
 rdf=root.find(tag(R,'RDF'))
 if rdf is None:rdf=ET.SubElement(root,tag(R,'RDF'))
 desc=next((d for d in rdf if d.tag==tag(R,'Description')),None)
 if desc is None:desc=ET.SubElement(rdf,tag(R,'Description'),{tag(R,'about'):''})
 for parent in list(rdf):
  for tracks in parent.findall(tag(D,'Tracks')):
   for bag in tracks.findall(tag(R,'Bag')):
    for track in list(bag):
     if track.findtext(tag(D,'trackName'))==TRACK:bag.remove(track)
 tracks=desc.find(tag(D,'Tracks'))
 if tracks is None:tracks=ET.SubElement(desc,tag(D,'Tracks'))
 bag=tracks.find(tag(R,'Bag'))
 if bag is None:bag=ET.SubElement(tracks,tag(R,'Bag'))
 track=ET.SubElement(bag,tag(R,'li'),{tag(R,'parseType'):'Resource'})
 for k,v in [('trackName',TRACK),('trackType','Comment'),('frameRate','f'+str(rate.numerator)+(('s'+str(rate.denominator))if rate.denominator!=1 else''))]:ET.SubElement(track,tag(D,k)).text=v
 seq=ET.SubElement(ET.SubElement(track,tag(D,'markers')),tag(R,'Seq'))
 for m in sorted(markers,key=lambda m:float(m['start'])):
  a,b=float(m['start']),float(m['end'])
  if not math.isfinite(a)or not math.isfinite(b)or a<0 or b<=a:raise ValueError('잘못된 마커 시간입니다.')
  start,end=round(Fraction(str(a))*rate),round(Fraction(str(b))*rate)
  li=ET.SubElement(seq,tag(R,'li'),{tag(R,'parseType'):'Resource'})
  fields={'startTime':str(start),'duration':str(max(1,end-start)),'name':str(m.get('title')or'하이라이트')[:200],'comment':str(m.get('reason')or'자동 분석 후보 · 검수 필요')[:2000],'type':'Comment','guid':str(uuid.uuid5(uuid.NAMESPACE_URL,TRACK+':'+str(m.get('id',start))+':'+str(start)))}
  for k,v in fields.items():ET.SubElement(li,tag(D,k)).text=v
 return b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'+ET.tostring(root,encoding='utf-8')+b'\n<?xpacket end="w"?>'
def exclusive(path):
 if os.name!='nt':return open(path,'r+b')
 import ctypes,msvcrt
 from ctypes import wintypes
 create=ctypes.WinDLL('kernel32',use_last_error=True).CreateFileW
 create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE];create.restype=wintypes.HANDLE
 handle=create(str(path),0xC0000000,0,None,3,0x80,None)
 if handle==wintypes.HANDLE(-1).value:raise OSError('MP4가 다른 프로그램에서 열려 있거나 기록할 수 없습니다. 프리미어에서 닫고 다시 시도하세요.')
 return os.fdopen(msvcrt.open_osfhandle(handle,os.O_RDWR|os.O_BINARY),'r+b')
def embed(path,markers,fps):
 path=Path(path).resolve(strict=True)
 if path.suffix.lower()!='.mp4':raise ValueError('MP4만 직접 마킹합니다. OBS에서 MP4로 리먹스한 원본을 선택하세요.')
 with exclusive(path)as f:
  old_size=os.fstat(f.fileno()).st_size;all_boxes=list(boxes(f))
  if not{b'ftyp',b'moov',b'mdat'}<={b[3]for b in all_boxes}:raise ValueError('녹화 완료된 일반 MP4가 필요합니다.')
  previous=None;patches=[]
  for offset,n,head,kind,zero in all_boxes:
   if zero:
    if n>0xffffffff:raise ValueError('크기 미지정 대형 MP4는 먼저 리먹스하세요.')
    patches.append((offset,struct.pack('>I',n)))
   if kind==b'uuid':
    f.seek(offset+head)
    if f.read(16)==XMP:
     if n-head-16>32*1024*1024:raise ValueError('기존 XMP가 너무 큽니다.')
     previous=f.read(n-head-16);patches.append((offset+4,b'free'))
  xml=packet(markers,fps,previous);block=struct.pack('>I4s',24+len(xml),b'uuid')+XMP+xml
  old=[]
  for offset,new in patches:
   f.seek(offset);old.append({'offset':offset,'bytes':base64.b64encode(f.read(len(new))).decode()})
  directory=path.parent/'.obs-marker-backups';directory.mkdir(exist_ok=True)
  backup=directory/(path.name+'.'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]+'.json')
  journal={'path':str(path),'before_size':old_size,'after_size':old_size+len(block),'patches':old}
  with backup.open('x',encoding='utf-8')as out:json.dump(journal,out,ensure_ascii=False);out.flush();os.fsync(out.fileno())
  try:
   f.seek(old_size);f.write(block);f.flush();os.fsync(f.fileno())
   for offset,new in patches:f.seek(offset);f.write(new)
   f.flush();os.fsync(f.fileno())
  except BaseException:
   for change in old:f.seek(change['offset']);f.write(base64.b64decode(change['bytes']))
   f.truncate(old_size);f.flush();os.fsync(f.fileno());raise
 return {'path':str(path),'count':len(markers),'backup':str(backup),'added_bytes':len(block)}
def restore(backup):
 journal=json.loads(Path(backup).read_text(encoding='utf-8'))
 with exclusive(Path(journal['path']))as f:
  if os.fstat(f.fileno()).st_size!=journal['after_size']:raise ValueError('파일이 변경되어 자동 복구하지 않았습니다.')
  for change in journal['patches']:f.seek(change['offset']);f.write(base64.b64decode(change['bytes']))
  f.truncate(journal['before_size']);f.flush();os.fsync(f.fileno())
def export_source(source_id):
 from store import db
 from media import source_fps
 with db()as c:
  row=c.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone()
  if not row or row['trashed']or row['demo']:raise ValueError('실제 방송의 원본을 선택하세요.')
  if row['state']!='done':raise ValueError('방송 분석이 완료된 뒤 마커를 기록하세요.')
  path=Path(row['path']);fps=source_fps(str(path));stat=path.stat();expected=(stat.st_size,stat.st_mtime_ns)
 with db()as c:
  c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM sources WHERE id=?',(source_id,)).fetchone()
  if not row or row['trashed']or row['state']!='done':raise ValueError('방송 상태가 바뀌었습니다.')
  stat=path.stat()
  if expected!=(stat.st_size,stat.st_mtime_ns):raise ValueError('원본이 변경됐습니다. 녹화 종료 후 다시 시도하세요.')
  rows=c.execute('SELECT id,start,end,title,reason FROM clips WHERE source=? AND trashed=0 ORDER BY start,id',(source_id,)).fetchall();markers=[];seen=set()
  for r in rows:
   a,b=max(0,r['start']),min(row['duration'],r['end']);key=(round(a*fps),round(b*fps))
   if b<=a or key in seen:continue
   seen.add(key);markers.append({**dict(r),'start':a,'end':b})
  result=embed(path,markers,str(Fraction(fps).limit_denominator(100000)))
  stat=path.stat();meta=json.loads(row['meta']or'{}');meta['premiere_markers']=result
  c.execute('UPDATE sources SET fingerprint=?,meta=? WHERE id=?',(f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}',json.dumps(meta,ensure_ascii=False),source_id))
 return result
