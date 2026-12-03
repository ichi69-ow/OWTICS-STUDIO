/* Host adapter is injectable so export/approval ordering is exercised outside Adobe. */
class PremiereFlow {
 constructor(api,host,notify=()=>{}){this.api=api;this.host=host;this.notify=notify;this.busy=false;this.job=null}
 async start(input){
  if(this.busy)throw Error('이미 출력 중입니다.');
  if(!input.reviewed)throw Error('현재 시퀀스를 최종 검수한 뒤 체크하세요.');
  if(!input.clip||!input.preset)throw Error('작업 클립과 세로 MP4 출력 프리셋을 선택하세요.');
  this.busy=true;let finishSent=false;
  try{
   const sequence=await this.host.active();
   if(!sequence||!sequence.sequence_id||!sequence.project_id)throw Error('편집할 프로젝트와 시퀀스를 먼저 여세요.');
   if(!Number.isFinite(sequence.duration)||sequence.duration<1||sequence.duration>180)throw Error('1~180초짜리 숏츠 시퀀스를 선택하세요.');
   await this.host.save();
   this.job=await this.api('create',{clip:input.clip.id,rev:input.clip.rev,title:input.title,duration:sequence.duration,sequence_id:sequence.sequence_id,project_id:sequence.project_id,request_id:input.requestId,reviewed:true});
   this.notify('created',this.job);this.notify('rendering',this.job);
   const ok=await this.host.export(sequence.native,this.job.output,input.preset);
   if(!ok)throw Error('프리미어 출력이 취소되거나 실패했습니다.');
   const after=await this.host.active();
   if(!after||after.sequence_id!==sequence.sequence_id||after.project_id!==sequence.project_id||Math.abs(after.duration-sequence.duration)>.02)throw Error('출력 중 시퀀스가 바뀌었습니다. 다시 검수하세요.');
   finishSent=true;
   const result=await this.api('finish',{id:this.job.id,sequence_id:sequence.sequence_id,project_id:sequence.project_id});
   this.notify('checking',result);return result;
  }catch(error){
   // A lost finish response must not trigger a second export or duplicate upload.
   if(this.job&&!finishSent){try{await this.api('cancel',{id:this.job.id})}catch{}}
   this.notify('error',{message:error.message,id:this.job?.id});throw error;
  }finally{this.busy=false}
 }
}
if(typeof module!=='undefined')module.exports={PremiereFlow};
