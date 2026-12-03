/* Source-order edit operations. No DOM or media side effects. */
var CutEngine=(()=>{
 let serial=0;const clone=x=>JSON.parse(JSON.stringify(x)),uid=()=>('cut-'+Date.now().toString(36)+'-'+(++serial)),length=seq=>seq.reduce((n,s)=>n+s.b-s.a,0);
 function locate(seq,time){let offset=0;for(let i=0;i<seq.length;i++){const s=seq[i];if(time<offset+s.b-s.a-1e-8)return{index:i,offset,source:s.a+Math.max(0,time-offset)};offset+=s.b-s.a}return{index:seq.length,offset,source:seq.length?seq[seq.length-1].b:0}}
 function split(seq,time,fps=30){seq=clone(seq);const p=locate(seq,time);if(p.index>=seq.length)return seq;const s=seq[p.index],at=s.a+Math.round((time-p.offset)*fps)/fps;if(at-s.a<.5/fps||s.b-at<.5/fps)return seq;seq.splice(p.index,1,{...s,b:at,id:uid()},{...s,a:at,id:uid()});return seq}
 function erase(seq,ids,ripple){return clone(seq).flatMap(s=>ids.includes(s.id)?ripple?[]:[{...s,gap:true,id:uid()}]:[s])}
 function span(seq,a,b,ripple,fps=30){seq=split(split(seq,b,fps),a,fps);let t=0;const ids=[];for(const s of seq){const end=t+s.b-s.a;if(t>=a-.5/fps&&end<=b+.5/fps)ids.push(s.id);t=end}return erase(seq,ids,ripple)}
 function trim(seq,id,edge,value,bounds,fps=30){seq=clone(seq);const s=seq.find(x=>x.id===id);if(!s)return seq;value=Math.round(value*fps)/fps;if(edge==='a')s.a=Math.max(bounds[0],Math.min(s.b-1/fps,value));else s.b=Math.min(bounds[1],Math.max(s.a+1/fps,value));return seq}
 function move(seq,ids,target){seq=clone(seq);const moved=seq.filter(s=>ids.includes(s.id)),before=seq.slice(0,target).filter(s=>ids.includes(s.id)).length,rest=seq.filter(s=>!ids.includes(s.id));rest.splice(Math.max(0,target-before),0,...moved);return rest}
 function paste(seq,time,clipboard,fps=30){seq=split(seq,time,fps);const p=locate(seq,time);seq.splice(p.index,0,...clone(clipboard).map(s=>({...s,id:uid()})));return seq}
 function autoSplit(entries,captions,front,splits=[],fps=30){const out=[];for(const s of entries){const bounds=[s.a,s.b,...captions.filter(c=>c.text.trim()).flatMap(c=>[c.start-front,c.end-front]),...splits.map(t=>t-front)].filter(t=>t>=s.a&&t<=s.b).map(t=>Math.round(t*fps)/fps).sort((a,b)=>a-b),unique=bounds.filter((t,i)=>!i||t-bounds[i-1]>1e-7);for(let i=0;i<unique.length-1;i++)if(unique[i+1]>unique[i])out.push({a:unique[i]+front,b:unique[i+1]+front,gap:!!s.gap,mute:!!s.mute,id:(s.id||'src')+':'+unique[i].toFixed(6)+':'+unique[i+1].toFixed(6)})}return out}
 function join(seq,ids){const out=[];for(const s of clone(seq)){const p=out[out.length-1];if(p&&ids.includes(p.id)&&ids.includes(s.id)&&Math.abs(p.b-s.a)<1e-6&&p.gap===s.gap&&!!p.mute===!!s.mute){p.b=s.b}else out.push(s)}return out}
 return{join,clone,uid,length,locate,split,erase,span,trim,move,paste,autoSplit};
})();
if(typeof module!=='undefined')module.exports=CutEngine;
