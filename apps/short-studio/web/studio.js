const $ = id => document.getElementById(id);
const key = document.querySelector('meta[name=studio-key]').content;
let showTrash=false, showSamples=false, viewGeneration=0, trashBusy=false;
let current = null, items = [], preview = '', pendingSeek = null, lastList = '', busy = false;
const clipSelection={ids:new Set(),anchor:null};
const names = {render:'렌더링 대기',queue:'업로드 대기',mocked:'모의 업로드 완료',sent:'전송 완료',uploading:'전송 중',uncertain:'결과 확인 필요',blocked:'연결 확인 필요',error:'처리 오류'};
const stamp = n => new Date(Math.round(n*1000)).toISOString().slice(n>=3600?11:14,22);
async function post(path,payload){
 const r = await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Key':key},body:JSON.stringify(payload)});
 const data=await r.json();if(!r.ok)throw Error(data.error || '요청 실패');return data;
}
function el(tag,txt){const e=document.createElement(tag);e.textContent=txt;return e;}
function button(txt,fn){const b=el('button',txt);b.onclick=fn;return b;}
function feedback(t){$('feedback').textContent=t;if($('workflowmessage'))$('workflowmessage').textContent=t;}
async function update(){
 const view=viewGeneration; const r=await fetch('/api/state');if(!r.ok)throw Error('프로그램 연결을 확인해줘.');const s=await r.json();if(view!==viewGeneration)return;
 monitorView(s);
 $('listactive').textContent='작업 클립 · '+s.clips.filter(c=>!c.trashed&&!c.demo).length; $('listtrash').textContent='휴지통 · '+s.clips.filter(c=>c.trashed).length; $('listsamples').textContent='테스트 샘플 · '+s.clips.filter(c=>!c.trashed&&c.demo).length;$('listsamples').setAttribute('aria-pressed',String(showSamples&&!showTrash));$('listactive').setAttribute('aria-pressed',String(!showTrash&&!showSamples));$('listtrash').setAttribute('aria-pressed',String(showTrash));
 items=s.clips.filter(c=>Boolean(c.trashed)===showTrash&&(showTrash||Boolean(c.demo)===showSamples)); $('connection').textContent=s.status.chat || '프로그램 실행 중';
 const active=s.sources.filter(x=>!x.trashed&&(x.state==='processing'||x.state==='waiting'));
 const source=active[0]||s.sources.find(x=>!x.trashed);const bar=$('activity');
 bar.replaceChildren();
 if(source){
  const phases={processing:'분석 중',waiting:'분석 대기',done:'분석 완료',error:'분석 실패'};
  bar.append(el('span',source.path+'  ·  '+phases[source.state]+'  '+source.note));
  if(source.state==='error')bar.append(button('다시 시도',()=>action('retry',{source:source.id})));
 }else bar.textContent='녹화 파일 수신 대기 · 방송 종료 후 원본을 분석해.';
 if(s.status.obs)bar.append(el('div',s.status.obs));
 if(s.status.engine)bar.append(el('div',s.status.engine));
 if(!items.some(x=>x.id===current))current=items[0]?.id??null;
 const visibleIds=new Set(items.map(c=>c.id));for(const id of clipSelection.ids)if(!visibleIds.has(id))clipSelection.ids.delete(id);
 const signature=JSON.stringify([items,current,[...clipSelection.ids]]);
 if(signature!==lastList){
  const list=$('list');list.replaceChildren();$('count').textContent=items.length;
  items.forEach(c=>{
   let b=button('',e=>chooseListClip(c.id,e));
   b.className='clip'+(c.id===current?' active':'');
   b.append(el('span',(c.demo?'샘플':'방송')+' '+c.source+'   /   '+stamp(c.start)),el('b',c.title),el('small',c.reason+' · '+(c.trashed?'휴지통':c.state==='queue'&&c.approved_rev!==c.rev?'검수 대기 · MP4 완료':c.hold?'업로드 보류 · '+names[c.state]:names[c.state])));
   const row=el('div','');row.className='cliprow'+(c.kept?' keptclip':'');row.dataset.clipId=c.id;row.oncontextmenu=e=>openClipContext(e,c.id);if(c.kept)b.append(el('em','★ 나중에 숏츠'));const check=document.createElement('input');check.type='checkbox';check.className='clipcheck';check.dataset.clipId=c.id;check.checked=clipSelection.ids.has(c.id);check.setAttribute('aria-label','클립 #'+c.id+' 선택');check.onclick=e=>{e.stopPropagation();chooseListClip(c.id,e,true)};row.append(check,b);list.append(row);
  });
  if(!items.length){const empty=el('p',showTrash?'휴지통이 비어 있습니다.':'아직 생성된 클립이 없어.');empty.className='emptylist';list.append(empty);}
  lastList=signature;
 }
 syncClipSelection();
 const c=items.find(c=>c.id===current);
 $('captionpositionquick').disabled=!c||Boolean(c.trashed);
 $('apply').disabled=!c||busy||!c?.can_edit;
 $('localcopy').hidden=!c||c.trashed||c.can_edit||c.source_missing;
 $('relinkbox').hidden=!c||c.trashed||!c.source_missing;
 $('exportone').disabled=!c||!c.has_mp4||(c.rendered!==c.rev&&c.state!=='error');
 $('trashclip').hidden=!c||Boolean(c.trashed);$('restoreclip').hidden=!c||!c.trashed;$('approveclip').hidden=!c||Boolean(c.trashed);
 $('trashclip').disabled=trashBusy;$('restoreclip').disabled=trashBusy;$('rescan').disabled=!c||Boolean(c.trashed)||c.source_missing;
 if(!c){if(typeof stopPreview==='function')stopPreview();preview='';$('video').pause();$('video').removeAttribute('src');$('video').load();$('video').hidden=true;$('empty').hidden=false;$('empty').textContent=showTrash?'휴지통이 비어 있습니다.':'클립을 선택하세요.';$('title').textContent='클립을 선택해줘';$('reason').textContent='';$('download').hidden=true;$('edit').hidden=true;$('timeline').hidden=true;for(const id of ['hold','retry','youtube'])$(id).hidden=true;return;}
 $('togglepreview').disabled=Boolean(c.trashed||c.source_missing);if(c.trashed&&typeof stopPreview==='function')stopPreview();$('edit').hidden=Boolean(c.trashed);$('timeline').hidden=Boolean(c.trashed);
 if(typeof loadMenus==='function')loadMenus(c);
 $('trashclip').hidden=Boolean(c.trashed);$('restoreclip').hidden=!c.trashed;$('approveclip').hidden=Boolean(c.trashed);$('approveclip').disabled=c.rendered!==c.rev||!c.has_mp4||['sent','uploading','uncertain'].includes(c.state)||Boolean(c.has_session);
 $('reviewstate').textContent=c.approved_rev===c.rev?'현재 편집본 검수 완료 · 전송 순서 대기':'검수 미완료 · 자동 업로드되지 않습니다.';
 const policy=s.upload_policy||{};if(policy.until>s.now)$('reviewstate').textContent+=' / 업로드 한도 대기: '+new Date(policy.until*1000).toLocaleString('ko-KR');
 $('title').textContent=c.title;$('start').textContent=stamp(c.start);$('end').textContent=stamp(c.end);
 $('reason').textContent=(c.premiere_master?'프리미어 최종본 · 웹 편집 적용 시 원본 기준으로 다시 제작됩니다. / ':'')+c.reason+' · '+(c.end-c.start).toFixed(1)+'초';
 $('version').textContent='v'+c.rev+(c.rendered!==c.rev?' · 생성 중':'');
 const url=(c.has_mp4||c.trashed&&c.rendered)?'/media/'+c.id+'/'+c.rendered+'.mp4':'';
 if(preview!==url){preview=url;const v=$('video');v.pause();if(url)v.src=url;else v.removeAttribute('src');v.load();}
 $('video').hidden=!url||(typeof manualPreviewOn==='function'&&manualPreviewOn());$('empty').hidden=!!url||(typeof manualPreviewOn==='function'&&manualPreviewOn());$('empty').textContent=c.trashed?'보관된 영상이 없습니다. 복구하면 편집을 이어갈 수 있습니다.':'영상 생성 중…';
 $('download').hidden=c.trashed||!url||(c.rendered!==c.rev&&c.state!=='error');$('download').textContent=c.rendered!==c.rev?'이전 완성본 MP4 다운로드 ↓':'MP4 다운로드 ↓';$('download').href=url;$('download').download=c.title+'.mp4';
 let delivery=names[c.state]||c.state;
 if(c.state==='queue'&&!c.demo&&s.mode==='local')delivery='로컬 저장 · 유튜브 전송 꺼짐';
 if(c.state==='queue'&&c.ready_at>s.now&&(c.demo||s.mode!=='local'))delivery+=' · 편집 가능 '+Math.ceil(c.ready_at-s.now)+'초';
 if(s.mode==='local'&&c.has_mp4)delivery='MP4 로컬 저장 완료 · 업로드와 별개로 편집 가능'+(c.can_edit?'':' · 로컬 편집본 만들기 사용')+(c.note?' / 이전 전송 기록: '+c.note:'');
 if(c.hold)delivery+=' · 업로드 보류';
 if(c.slot)delivery+=' · '+new Date(c.slot).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST';
 $('delivery').textContent=c.trashed?'휴지통 · 복구할 수 있습니다.':c.state==='queue'&&c.approved_rev!==c.rev?'MP4 저장 완료 · 검수 완료를 눌러야 업로드됩니다.':s.mode==='local'?delivery:(c.note||delivery);
 $('hold').hidden=c.trashed||!['render','queue'].includes(c.state);$('hold').textContent=c.hold?'대기열 재개':'대기열 보류';
 $('retry').hidden=c.trashed||!['error','blocked'].includes(c.state);
 $('youtube').hidden=!c.youtube;if(c.youtube)$('youtube').href='https://youtu.be/'+encodeURIComponent(c.youtube);
}
async function refresh(){try{await update();}catch(err){$('release').textContent='서버 연결 끊김 · 마지막 수신 상태';feedback(err.message);}}
async function action(route,data){try{await post(route,data);await refresh();}catch(e){feedback(e.message);}}
$('video').addEventListener('loadedmetadata',()=>{if(pendingSeek&&preview.endsWith('/'+pendingSeek.rev+'.mp4')&&current===pendingSeek.id){$('video').currentTime=Math.min(pendingSeek.time,$('video').duration-.1);pendingSeek=null;}});
$('edit').onsubmit=async e=>{
 e.preventDefault();const c=items.find(c=>c.id===current);if(!c||busy)return;
 busy=true;$('apply').disabled=true;
 try{const res=await post('edit',{id:c.id,rev:c.rev,command:$('command').value});
 pendingSeek={id:c.id,rev:res.rev,time:res.end!==c.end?Math.max(0,res.end-res.start-4):0};
 $('command').value='';feedback('수정했어. 새 미리보기를 만드는 중이야.');}
 catch(err){feedback(err.message);}finally{busy=false;await refresh();}
};
document.querySelectorAll('[data-cmd]').forEach(b=>b.onclick=()=>{$('command').value=b.dataset.cmd;$('command').focus();});
$('hold').onclick=()=>{const c=items.find(c=>c.id===current);if(c)action('hold',{id:c.id,hold:!c.hold});};
$('retry').onclick=()=>action('retry',{id:current});
$('demo').onclick=()=>action('demo',{});
$('guide').onclick=()=>$('help').showModal();$('close').onclick=()=>$('help').close();
(async function loop(){await refresh();setTimeout(loop,1400);})();

function clipStatus(c,s){
 if(c.hold && ['render','queue'].includes(c.state)) return '업로드 보류 · 로컬 편집·MP4 저장 가능';
 if(c.state==='queue'){
  if(!c.demo && s.mode==='local')return '로컬 저장 · 유튜브 전송 꺼짐';
  if(c.retry_at>s.now)return (c.note||'재시도 대기')+' · '+Math.ceil(c.retry_at-s.now)+'초 뒤 재시도';
  if(c.ready_at>s.now)return '편집 유예 · '+Math.ceil(c.ready_at-s.now)+'초 남음';
  return c.demo?'모의 업로드 대기':'전송 차례 대기';
 }
 return [names[c.state]||c.state,c.note].filter(Boolean).join(' · ');
}
function monitorView(s){
 const m=s.monitor, j=m.job, real=s.clips.filter(c=>!c.demo&&!c.trashed);
 $('release').textContent='v'+s.version+' · '+new Date(s.now*1000).toLocaleTimeString('ko-KR');
 $('obsStatus').textContent=m.obs;
 const mode={local:'로컬 저장',private:'검수 완료본만 비공개 전송',scheduled:'예약 공개 자동 업로드'};
 $('ytStatus').textContent=(mode[s.mode]||s.mode)+(s.mode==='local'?'':s.has_token?' · 인증 파일 있음':' · 계정 연결 필요');if(s.upload_policy)$('ytStatus').textContent+=' · 최근 24시간 '+s.upload_policy.sent24+'/'+s.upload_policy.daily_max+'편 · '+s.upload_policy.interval_minutes+'분 간격';
 const pct=j.total>0?Math.max(0,Math.min(100,Math.floor(100*j.done/j.total))):null;
 const waiting=s.sources.some(x=>x.state==='waiting')||s.clips.some(c=>c.state==='render');
 $('liveJob').textContent=j.stage?j.kind+' #'+j.item+' · '+j.stage+(pct===null?'':' · '+pct+'%')+' · 작업 시작 후 '+Math.max(0,Math.floor(s.now-j.started))+'초':waiting?'다음 작업 준비 중':'현재 분석·렌더·전송 작업 없음';
 $('meter').hidden=pct===null;if(pct!==null){$('meter').max=100;$('meter').value=pct;}
 const last=s.sources.find(x=>!x.demo);
 const phases={waiting:'분석 대기',processing:'분석 중',done:'분석 완료',error:'분석 실패'};
 const related=last?real.filter(c=>c.source===last.id):[];
 $('realSummary').textContent=last?'최근 실제 녹화 · '+last.path+' · '+phases[last.state]+' · 클립 '+related.length+'개 / 전송 완료 '+related.filter(c=>c.state==='sent').length+'개'+(last.note?' · '+last.note:''):'아직 실제 녹화가 접수되지 않았어.';
 if(!$('jobs').closest('details').open)return;
 const rows=[];
 for(const src of s.sources.filter(x=>!x.trashed)){
  rows.push(el('p',(src.demo?'샘플':'녹화')+' #'+src.id+' · '+src.path+' · '+phases[src.state]+' '+src.note));
  for(const c of s.clips.filter(x=>x.source===src.id&&!x.trashed)){
   const row=el('div','클립 #'+c.id+' '+c.title+' · '+clipStatus(c,s));
   if(c.slot)row.append(' · 공개 예정 '+new Date(c.slot).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST');
   if(c.youtube){const a=el('a',' YouTube에서 열기');a.href='https://youtu.be/'+encodeURIComponent(c.youtube);a.target='_blank';a.rel='noreferrer';row.append(a);}
   rows.push(row);
  }
 }
 $('jobs').replaceChildren(...rows);
 $('history').replaceChildren(...m.history.map(e=>el('li',new Date(e.at*1000).toLocaleTimeString('ko-KR')+' · '+e.kind+' #'+e.item+' · '+e.stage)));
}

async function exportMP4(all=false){try{const r=await post('export',all?{}:{id:current});feedback(r.count+'개 MP4를 저장했습니다. '+r.folder);}catch(e){feedback(e.message)}}
$('exportone').onclick=()=>exportMP4(false);$('exportall').onclick=()=>exportMP4(true);
$('openexports').onclick=()=>action('open_exports',{});
$('localcopy').onclick=async()=>{try{const r=await post('local_copy',{id:current});current=r.id;lastList='';feedback('기존 전송 기록은 보존하고 새 로컬 편집본을 만들었습니다.');await refresh()}catch(e){feedback(e.message)}};

$('relink').onclick=()=>{const c=items.find(c=>c.id===current);if(c)action('relink',{source:c.source,path:$('sourcepath').value})};

function switchList(trash,samples=false){if(trashBusy)return;clipSelection.ids.clear();clipSelection.anchor=null;showTrash=trash;showSamples=samples;viewGeneration++;current=null;lastList='';refresh()}
$('listactive').onclick=()=>switchList(false);$('listtrash').onclick=()=>switchList(true);
async function moveClip(route){const c=items.find(c=>c.id===current);if(!c||trashBusy)return;const index=items.findIndex(x=>x.id===c.id),nextId=items[index+1]?.id??items[index-1]?.id??null,originView=showTrash;trashBusy=true;try{if(route==='trash'){stopPreview();const v=$('video');v.pause();v.removeAttribute('src');v.load();preview='';}await post(route,{id:c.id});viewGeneration++;if(current===c.id&&showTrash===originView)current=nextId;items=items.filter(x=>x.id!==c.id);lastList='';await refresh();feedback(route==='trash'?'클립 #'+c.id+' 한 개를 휴지통으로 옮겼습니다.':'클립 #'+c.id+'을 복구했습니다. 작업 클립에서 확인하세요.')}catch(e){feedback(e.message)}finally{trashBusy=false;await refresh()}}
$('trashclip').onclick=()=>moveClip('trash');$('restoreclip').onclick=()=>moveClip('restore');
$('approveclip').onclick=async()=>{try{const p=await post('approve',{id:current});await refresh();feedback(p.until>Date.now()/1000?'검수 완료를 저장했습니다. 업로드 한도 대기가 끝나면 순서대로 전송합니다.':'검수 완료본만 간격을 두고 비공개로 전송합니다.')}catch(e){feedback(e.message)}};

$('listsamples').onclick=()=>switchList(false,true);

$('premieremarkers').onclick=async()=>{const c=items.find(x=>x.id===current);if(!c||c.trashed)return feedback('실제 방송의 클립을 선택하세요.');const b=$('premieremarkers');b.disabled=true;try{const r=await post('premiere_markers',{source:c.source});feedback('원본 MP4에 하이라이트 마커 '+r.count+'개를 기록했습니다. 이 MP4를 프리미어에 새로 불러오세요. · '+r.path)}catch(e){feedback(e.message)}finally{b.disabled=false}};

// BEGIN CLIP LIST MULTISELECT
function syncClipSelection(){
 const n=clipSelection.ids.size;
 $('clipselectioncount').textContent=n+'개 선택';
 $('trashselectedclips').textContent='선택 '+n+'개 휴지통으로';$('trashselectedclips').hidden=showTrash;
 $('restoreselectedclips').hidden=!showTrash;
 for(const id of ['trashselectedclips','restoreselectedclips','clearclipselection'])$(id).disabled=trashBusy||!n;
 const all=$('selectvisibleclips');all.disabled=trashBusy||!items.length;all.checked=!!items.length&&n===items.length;all.indeterminate=n>0&&n<items.length;
 for(const id of ['listactive','listtrash','listsamples'])$(id).disabled=trashBusy;
 for(const row of $('list').querySelectorAll('.cliprow')){const selected=clipSelection.ids.has(Number(row.dataset.clipId));row.classList.toggle('multiselected',selected);const check=row.querySelector('.clipcheck');check.checked=selected;check.disabled=trashBusy;row.querySelector('button').setAttribute('aria-pressed',String(selected))}
}
function chooseListClip(id,event={},checkbox=false){
 if(trashBusy)return;
 const order=items.map(c=>c.id),anchor=order.indexOf(clipSelection.anchor),index=order.indexOf(id);if(index<0)return;
 if(event.shiftKey&&anchor>=0){if(!event.ctrlKey&&!event.metaKey)clipSelection.ids.clear();for(const cid of order.slice(Math.min(anchor,index),Math.max(anchor,index)+1))clipSelection.ids.add(cid)}
 else if(checkbox||event.ctrlKey||event.metaKey){if(clipSelection.ids.has(id))clipSelection.ids.delete(id);else clipSelection.ids.add(id);clipSelection.anchor=id}
 else{clipSelection.ids.clear();clipSelection.ids.add(id);clipSelection.anchor=id;current=id;pendingSeek=null;feedback('');$('command').value='';refresh()}
 syncClipSelection();
}
function selectAllVisibleClips(selected=true){if(trashBusy)return;clipSelection.ids.clear();if(selected)for(const c of items)clipSelection.ids.add(c.id);clipSelection.anchor=items[0]?.id??null;syncClipSelection()}
async function moveSelectedClips(route){
 if(trashBusy)return;
 const targets=items.filter(c=>clipSelection.ids.has(c.id)).map(c=>c.id);if(!targets.length)return;
 if((route==='restore')!==showTrash)return;
 const oldCurrent=current,index=items.findIndex(c=>c.id===current),targetSet=new Set(targets),nextId=items.slice(index+1).find(c=>!targetSet.has(c.id))?.id??[...items.slice(0,index)].reverse().find(c=>!targetSet.has(c.id))?.id??null;
 const done=[],failed=[];trashBusy=true;syncClipSelection();
 try{
  if(route==='trash'&&targetSet.has(current)){if(typeof stopPreview==='function')stopPreview();const v=$('video');v.pause();v.removeAttribute('src');v.load();preview=''}
  for(const id of targets){try{await post(route,{id});done.push(id);clipSelection.ids.delete(id)}catch(e){failed.push({id,error:e.message})}feedback((route==='trash'?'휴지통 이동':'복구')+' 중 · '+(done.length+failed.length)+' / '+targets.length)}
  viewGeneration++;if(done.includes(oldCurrent)&&current===oldCurrent)current=nextId;
  items=items.filter(c=>!done.includes(c.id));lastList='';await refresh();
  feedback((route==='trash'?'휴지통 이동':'복구')+' '+done.length+'개 완료'+(failed.length?' · '+failed.length+'개 실패: '+failed.map(x=>'#'+x.id+' '+x.error).join(' / '):' · '+(route==='trash'?'휴지통에서 복구할 수 있습니다.':'작업 목록에서 확인하세요.')));
 }finally{trashBusy=false;syncClipSelection()}
}
$('selectvisibleclips').onchange=e=>selectAllVisibleClips(e.target.checked);
$('clearclipselection').onclick=()=>selectAllVisibleClips(false);
$('trashselectedclips').onclick=()=>moveSelectedClips('trash');
$('restoreselectedclips').onclick=()=>moveSelectedClips('restore');
document.addEventListener('keydown',e=>{
 if(!e.target.closest('#list,#clipbulkbar')||e.target.closest('textarea,select,[contenteditable=true]'))return;
 if(e.target.matches('input:not([type=checkbox])'))return;
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='a'){e.preventDefault();e.stopImmediatePropagation();selectAllVisibleClips();return}
 if(e.key==='Escape'){e.preventDefault();selectAllVisibleClips(false);return}
 if(e.key==='Delete'&&clipSelection.ids.size){e.preventDefault();e.stopImmediatePropagation();if(!showTrash)moveSelectedClips('trash')}
},true);
// END CLIP LIST MULTISELECT

let clipContextIds=[];
function hideClipContext(){$('clipcontextmenu').hidden=true}
function openClipContext(event,id){event.preventDefault();if(trashBusy||showTrash)return;hideClipContext();if(!clipSelection.ids.has(id)){clipSelection.ids.clear();clipSelection.ids.add(id);clipSelection.anchor=id;syncClipSelection()}clipContextIds=items.filter(c=>clipSelection.ids.has(c.id)).map(c=>c.id);const menu=$('clipcontextmenu');menu.hidden=false;menu.style.left=Math.max(5,Math.min(event.clientX,window.innerWidth-240))+'px';menu.style.top=Math.max(5,Math.min(event.clientY,window.innerHeight-120))+'px';$('markcliplater').textContent='★ 나중에 숏츠로 만들기 · '+clipContextIds.length+'개';$('markcliplater').focus()}
async function markClipsLater(kept){const ids=[...clipContextIds];hideClipContext();if(!ids.length)return;try{await post('keep_clips',{ids,kept});for(const c of items)if(ids.includes(c.id))c.kept=kept;lastList='';await refresh();feedback(ids.length+'개 클립 '+(kept?'표시를 저장했습니다.':'표시를 해제했습니다.'))}catch(e){feedback(e.message)}}
$('markcliplater').onclick=()=>markClipsLater(true);$('unmarkcliplater').onclick=()=>markClipsLater(false);
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#clipcontextmenu'))hideClipContext()});document.addEventListener('keydown',e=>{if(e.key==='Escape')hideClipContext()});$('list').addEventListener('scroll',hideClipContext);window.addEventListener('resize',hideClipContext);

$('premierepanel').onclick=()=>$('premierehelp').showModal();$('closepremiere').onclick=()=>$('premierehelp').close();
