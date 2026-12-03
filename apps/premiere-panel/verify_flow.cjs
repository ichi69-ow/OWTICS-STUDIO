const assert=require('assert'),{PremiereFlow}=require('./panel/core.js');
const sample={native:{},name:'test',sequence_id:'s1',project_id:'p1',duration:2};
let calls=[],exportCount=0,sequence={...sample},exportOk=true;
const api=async(name,data)=>{calls.push({name,data});return name==='create'?{id:'job',output:'C:/QA/render.mp4'}:{id:'job',state:'rendering'}};
const host={active:async()=>sequence,save:async()=>{},export:async()=>{exportCount++;return exportOk}};
const input={clip:{id:7,rev:3},reviewed:true,preset:'test.epr',title:'최종본',requestId:'request-123'};
(async()=>{
 let flow=new PremiereFlow(api,host);await assert.rejects(()=>flow.start({...input,reviewed:false}));assert.equal(calls.length,0);
 await flow.start(input);assert.deepEqual(calls.map(x=>x.name),['create','finish']);assert.equal(calls[0].data.reviewed,true);assert.equal(calls[1].data.sequence_id,'s1');assert.equal(exportCount,1);
 calls=[];exportOk=false;flow=new PremiereFlow(api,host);await assert.rejects(()=>flow.start(input));assert.deepEqual(calls.map(x=>x.name),['create','cancel']);
 calls=[];exportOk=true;host.export=async()=>{sequence={...sample,sequence_id:'other'};return true};flow=new PremiereFlow(api,host);await assert.rejects(()=>flow.start(input));assert.deepEqual(calls.map(x=>x.name),['create','cancel']);
 sequence=sample;calls=[];host.export=async()=>true;flow=new PremiereFlow(async(name,data)=>{if(name==='finish')throw Error('connection lost');return api(name,data)},host);await assert.rejects(()=>flow.start(input));assert.deepEqual(calls.map(x=>x.name),['create'],'lost finish caused cancellation or re-export');
 flow.busy=true;await assert.rejects(()=>flow.start(input));
 console.log('PASS: explicit review gate, correct sequence/export ordering, cancelled export, changed sequence, lost response without duplicate export, double-click guard');
})().catch(e=>{console.error(e);process.exitCode=1});
