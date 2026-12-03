const ppro=require('premierepro');
const uxp=require('uxp');
const {PremiereFlow}=require('./core.js');
const $=id=>document.getElementById(id);
const base='http://127.0.0.1:8765';let studioKey='',clip=null,clips=[],preset=localStorage.getItem('obs.premiere.preset')||'',lastJob=localStorage.getItem('obs.premiere.job')||'',pollTimer=0;
function text(message){$('status').textContent=message}
async function connect(){
 const r=await fetch(base+'/');if(!r.ok)throw Error('쇼츠 편집실을 먼저 실행하세요.');
 const html=await r.text(),match=html.match(/name="studio-key" content="([a-f0-9]+)"/);
 if(!match)throw Error('쇼츠 편집실 연결 키를 읽지 못했습니다.');studioKey=match[1];
}
async function api(action,body={},retry=true){
 if(!studioKey)await connect();
 let r;try{r=await fetch(base+'/api/premiere/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Key':studioKey},body:JSON.stringify(body)})}catch(e){if(retry)return api(action,body,false);throw e}
 if(r.status===403&&retry){studioKey='';return api(action,body,false)}
 const result=await r.json();if(!r.ok)throw Error(result.error||'편집실 요청 실패');return result;
}
const host={
 async active(){const project=await ppro.Project.getActiveProject();if(!project)return null;const sequence=await project.getActiveSequence();if(!sequence)return null;return {native:sequence,name:sequence.name,sequence_id:sequence.guid.toString(),project_id:project.guid.toString(),duration:(await sequence.getEndTime()).seconds}},
 async save(){const project=await ppro.Project.getActiveProject();if(!await project.save())throw Error('프로젝트를 먼저 저장하세요.');},
 async export(sequence,path,presetPath){return ppro.EncoderManager.getManager().exportSequence(sequence,ppro.Constants.ExportType.IMMEDIATELY,path,presetPath,true)}
};
const flow=new PremiereFlow(api,host,(stage,job)=>{
 if(stage==='created'){lastJob=job.id;localStorage.setItem('obs.premiere.job',lastJob)}
 text(stage==='rendering'?'프리미어 MP4 출력 중…':stage==='checking'?'출력 완료 확인 중 · 파일 검사 후 업로드 순서 대기':stage==='error'?job.message:'출력 작업 준비');
});
function renderClips(){const list=$('clips');list.innerHTML='';for(const row of clips.filter(c=>!$('onlykept').checked||c.kept)){const b=document.createElement('button');b.textContent=(row.kept?'★ ':'')+'#'+row.id+' · '+row.title;b.onclick=()=>{clip=row;$('selected').textContent='#'+row.id+' · 편집실 v'+row.rev;$('title').value=row.title;$('reviewed').checked=false};list.appendChild(b)}}
async function refresh(){const state=await api('list');clips=state.clips;$('connection').textContent='쇼츠 편집실 연결됨 · '+(state.mode==='local'?'로컬 저장 모드 · 업로드 보류':'검수 완료본만 비공개 전송');renderClips()}
async function checkStatus(){if(!lastJob)return;const job=await api('status',{id:lastJob});const labels={rendering:'프리미어 출력 또는 완료 확인 대기',checking:'MP4 검사 중',ready:'완성 MP4 저장 · 업로드 순서 대기',local_only:'MP4 저장 완료 · 편집실이 로컬 모드라 업로드 보류',cancelled:'취소됨 · 출력 파일 보존',error:'출력 확인 실패'};text((labels[job.state]||job.state)+(job.upload_state?' / '+job.upload_state:'')+'\n'+(job.delivery_note||job.note||'')+(job.youtube?'\nYouTube: '+job.youtube:''));if(job.state==='rendering'||job.state==='checking'||job.state==='ready'&&['queue','uploading','blocked'].includes(job.upload_state))pollTimer=setTimeout(()=>checkStatus().catch(e=>text(e.message)),2500)}
function run(fn){return async()=>{try{await fn()}catch(e){text(e.message)}}}
$('refresh').onclick=run(refresh);$('onlykept').onchange=renderClips;
$('preset').onclick=run(async()=>{const f=await uxp.storage.localFileSystem.getFileForOpening({types:['epr']});if(f){preset=f.nativePath;localStorage.setItem('obs.premiere.preset',preset);$('presetname').textContent=f.name;$('reviewed').checked=false}});
$('sequence').onclick=run(async()=>{const s=await host.active();if(!s)throw Error('시퀀스를 먼저 여세요.');$('sequencename').textContent=s.name+' · '+s.duration.toFixed(2)+'초';$('reviewed').checked=false});
$('import').onclick=run(async()=>{if(!clip)throw Error('클립을 선택하세요.');const media=await api('media',{clip:clip.id}),project=await ppro.Project.getActiveProject();if(!project)throw Error('프로젝트를 먼저 여세요.');if(!await project.importFiles([media.path],true,await project.getRootItem(),false))throw Error('MP4 가져오기에 실패했습니다.');text('MP4를 프로젝트에 가져왔습니다. 타임라인에서 편집한 뒤 최종 시퀀스를 선택하세요.')});
$('title').oninput=()=>{$('reviewed').checked=false};
$('send').onclick=run(async()=>{if(flow.busy)return;$('send').disabled=true;clearTimeout(pollTimer);try{await flow.start({clip,title:$('title').value.trim(),reviewed:$('reviewed').checked,preset,requestId:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)});await checkStatus()}finally{$('send').disabled=false;$('reviewed').checked=false}});
$('statusrefresh').onclick=run(async()=>{clearTimeout(pollTimer);await checkStatus()});
$('cancel').onclick=run(async()=>{if(!lastJob)return;clearTimeout(pollTimer);await api('cancel',{id:lastJob});await checkStatus()});
uxp.entrypoints.setup({panels:{obsShorts:{show(){refresh().then(()=>checkStatus()).catch(e=>text(e.message))}}}});
