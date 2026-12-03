/* Riftwatch. Rendering and wall-clock time stay outside this deterministic engine. */
const Rift = (() => {
  const heroes = [
    ['apollo','sun','bolt',4,17,1.00,151], ['monkey','sun','blast',5,23,1.52,118],
    ['herc','sun','pierce',4,22,1.32,115], ['mermaid','tide','bind',4,14,1.10,146],
    ['snow','tide','blast',5,21,1.44,137], ['guanyin','tide','bolt',3,12,.81,133],
    ['fox','grove','bind',3,14,1.04,131], ['fairy','grove','bolt',4,15,.78,132],
    ['guan','grove','pierce',5,27,1.52,125], ['thor','forge','blast',5,27,1.65,126],
    ['odin','forge','pierce',5,24,1.34,164], ['witch','forge','bind',4,17,1.18,145]
  ].map(([id,faction,role,cost,damage,delay,range])=>({id,faction,role,cost,damage,delay,range}));
  const byId=Object.fromEntries(heroes.map(h=>[h.id,h]));
  const pads=[[142,61],[245,106],[368,127],[517,81],[225,211],[565,212],[246,311],[377,294],[515,340]];
  const goal=[750,211];
  const factions=['sun','tide','grove','forge'], roles=['bolt','blast','bind','pierce'];
  const relics=['lens','bell','anchor','cinder','mint','crown','hourglass','quill','bastion','prism','chain','flask'];
  const contracts=['calm','rush','armor','air','swarm','vow'];
  const sectors=['upland','bog','aurora','ruins','caravan','crosswind'];
  const targets=['first','strong','weak','near'];
  const kinds={
    foot:[1,1,0,1], run:[.65,1.48,0,1], plate:[1.65,.81,5,2], swarm:[.49,1.13,0,1],
    wing:[.85,1.14,0,1], medic:[1.00,.94,0,2], ram:[5.8,.67,5,5], queen:[5.1,.81,2,5], seer:[5.5,.76,2,5]
  };
  const bosses=['ram','queen','seer'];
  const bossAt=w=>w%4===0?bosses[(w/4-1)%3]:null;
  function hash(seed){let h=2166136261;for(const c of String(seed)){h=Math.imul(h^c.charCodeAt(0),16777619)}return h>>>0}
  function rng(s,key){let n=(s[key]+0x6d2b79f5)>>>0;s[key]=n;let t=Math.imul(n^(n>>>15),n|1);t^=t+Math.imul(t^(t>>>7),t|61);return ((t^(t>>>14))>>>0)/4294967296}
  function sample(s,key,values,n){let pool=values.slice(),out=[];while(out.length<n&&pool.length)out.push(pool.splice(Math.floor(rng(s,key)*pool.length),1)[0]);return out}
  function unit(id,pad=-1){return {id,pad,copies:1,spec:null,target:'first',spent:byId[id].cost}}
  const star=u=>u.copies>=9?3:u.copies>=3?2:1;
  const has=(s,id)=>s.relics.includes(id);
  const countOn=s=>s.units.filter(u=>u.pad>=0).length;
  const maxHp=s=>22+(s.doctrine==='ward'?6:0)+(has(s,'bastion')?5:0);
  const die= (s,key)=>1+Math.floor(rng(s,key)*6);
  function route(lane,inner,air=false){
    const y=v=>lane?422-v:v;
    let pts=air?[[26,y(105)],[367,y(153)],goal]:[[26,y(105)],[112,y(105)],[184,y(155)],...(inner?[[286,y(194)],[338,211],[457,211],[526,y(154)]]:[[275,y(68)],[421,y(68)],[520,y(129)]]),[600,y(159)],[674,y(190)],goal];
    let total=0;const lengths=pts.slice(1).map((p,i)=>{const d=Math.hypot(p[0]-pts[i][0],p[1]-pts[i][1]);total+=d;return d});
    return {pts,lengths,total};
  }
  function placeAt(e){let d=e.travel;for(let i=0;i<e.path.lengths.length;i++){let l=e.path.lengths[i];if(d<=l){let a=e.path.pts[i],b=e.path.pts[i+1];e.x=a[0]+(b[0]-a[0])*d/l;e.y=a[1]+(b[1]-a[1])*d/l;return}d-=l} [e.x,e.y]=goal}
  function market(s){return sample(s,'shopRng',heroes.map(h=>h.id),4)}
  function create(seed,difficulty='standard'){
    seed=String(seed).trim().slice(0,40)||'RIFT-01';
    const s={version:1,seed,difficulty,phase:'prep',wave:1,gold:13,hp:22,cap:4,invest:0,doctrine:'artillery',routes:[true,false],
      units:[unit('apollo',2),unit('mermaid',7)],relics:[],offers:[],locked:false,contract:'calm',contracts:[],report:null,
      shopRng:hash(seed+'market'),worldRng:hash(seed+'world'),combatRng:0,perches:[],last:{mode:'foot',lane:0},draft:[],totalKills:0};
    s.perches=sample(s,'worldRng',[0,1,2,3,4,5,6,7,8],3);
    s.sector=sample(s,'worldRng',sectors,1)[0];s.paths=[];
    s.offers=market(s); s.offers[0]='apollo';if(new Set(s.offers).size<4)s.offers[0]=heroes.find(h=>!s.offers.includes(h.id)).id;
    prepare(s);return s;
  }
  function prepare(s){
    s.contract='calm';s.contracts=['calm',...sample(s,'worldRng',contracts.slice(1),2)];
    const types=s.wave===1?['foot','run']:s.wave<4?['foot','run','swarm','plate']:['run','swarm','plate','wing','medic'];
    s.forecast={primary:sample(s,'worldRng',types,1)[0],secondary:s.wave===1?'foot':s.last.mode,reason:s.last.reason,lane:s.wave===1?0:s.last.lane,boss:bossAt(s.wave)};
    s.combatRng=hash(s.seed+'combat'+s.wave);s.dice=[die(s,'combatRng'),die(s,'combatRng')];
    if(has(s,'prism'))s.dice.push(die(s,'combatRng'));
  }
  function buy(s,i,pad=-1){
    const id=s.offers[i],h=byId[id];if(s.phase!=='prep'||!h||s.gold<h.cost)return false;
    let u=s.units.find(u=>u.id===id);if(u&&u.copies>=9)return false;
    if(!u){if(s.units.length>=12)return false;u=unit(id,-1);s.units.push(u);
      if(countOn(s)<s.cap){const spots=[pad,2,7,5,4,1,6,3,8,0];u.pad=spots.find(p=>Number.isInteger(p)&&p>=0&&p<9&&!s.units.some(v=>v.pad===p))??-1}
    }else{u.copies++;u.spent+=h.cost}
    s.gold-=h.cost;s.offers[i]=null;return true;
  }
  function deploy(s,id,pad){
    let u=s.units.find(a=>a.id===id);
    if(s.phase!=='prep'||!u||!Number.isInteger(pad)||pad< -1||pad>=pads.length)return false;
    let other=pad>=0?s.units.find(a=>a.pad===pad):null;
    if(u.pad<0&&!other&&pad>=0&&countOn(s)>=s.cap)return false;
    if(other&&other!==u)other.pad=u.pad;
    u.pad=pad;return true;
  }
  function reserve(s,id){let u=s.units.find(v=>v.id===id);return !!u&&deploy(s,id,-1)}
  function sell(s,id){let u=s.units.find(v=>v.id===id);if(s.phase!=='prep'||!u||s.units.length<=1)return false;
    s.gold+=Math.max(1,Math.floor(u.spent*.65));s.units.splice(s.units.indexOf(u),1);return true}
  function specialize(s,id,kind){let u=s.units.find(v=>v.id===id);if(s.phase!=='prep'||!u||u.spec||!['power','reach'].includes(kind)||s.gold<5)return false;u.spec=kind;u.spent+=5;s.gold-=5;return true}
  function shopRoll(s){if(s.phase!=='prep'||s.gold<2)return false;s.gold-=2;s.offers=market(s);s.locked=false;return true}
  function capCost(s){return 6+2*(s.cap-4)}
  function finance(s,k){if(s.phase!=='prep')return false;let cost=k==='cap'?capCost(s):k==='invest'?6:4;
    if(s.gold<cost||!['cap','invest','repair'].includes(k)||(k==='cap'&&s.cap>=9)||(k==='invest'&&s.invest>=4)||(k==='repair'&&s.hp>=maxHp(s)))return false;
    s.gold-=cost;if(k==='cap')s.cap++;if(k==='invest')s.invest++;if(k==='repair')s.hp=Math.min(maxHp(s),s.hp+5);return true}
  function doctrine(s,k){if(s.phase!=='prep'||s.wave!==1||!['artillery','ward','trade'].includes(k))return false;let lost=maxHp(s)-s.hp;s.doctrine=k;s.hp=maxHp(s)-lost;return true}
  function traits(s){let f={},r={};for(const u of s.units.filter(u=>u.pad>=0)){let h=byId[u.id];f[h.faction]=(f[h.faction]||0)+1;r[h.role]=(r[h.role]||0)+1}return {f,r}}
  function stats(s,u,t=traits(s)){
    const h=byId[u.id], tier=star(u), family=t.f[h.faction]||0,job=t.r[h.role]||0;
    const sun=(t.f.sun||0)>=2, grove=(t.f.grove||0)>=2, forge=(t.f.forge||0)>=2;
    return {range:h.range+(u.spec==='reach'?41:0)+(s.perches.includes(u.pad)?18:0)+(has(s,'lens')?14:0),
      power:h.damage*[1,1.8,3.25][tier-1]*(u.spec==='power'?1.43:1)*(sun?(t.f.sun===3?1.23:1.12):1)*(has(s,'cinder')?1.14:1)*(s.sector==='upland'&&s.perches.includes(u.pad)?1.30:1),
      delay:h.delay*(grove?(t.f.grove===3?.77:.88):1)*(u.spec==='reach'?.92:1),
      pen:(forge?(t.f.forge===3?8:4):0)+(h.role==='pierce'?8:0),
      synergy:job>=2, family, job};
  }
  function intel(s){let t=traits(s),north=0,south=0;for(const u of s.units.filter(v=>v.pad>=0)){let p=pads[u.pad];let weight=star(u);if(p[1]<190)north+=weight;if(p[1]>232)south+=weight}
    const reason=['blast','pierce','bind','bolt'].find(role=>t.r[role]>=2)||(s.routes.every(Boolean)?'merge':'base');
    const mode={blast:'plate',pierce:'swarm',bind:'wing',bolt:'plate',merge:'wing',base:'run'}[reason];
    return {lane:north===south?1-s.forecast.lane:north<south?0:1,mode,reason};
  }
  function buildQueue(s){
    const f=s.forecast,c=s.contract, st={v:hash(s.seed+'order'+s.wave)}, factor=s.difficulty==='siege'?1.24:s.difficulty==='learn'?.80:1;
    const n=Math.round((9+s.wave*2.05+(c==='swarm'?5:0))*Math.min(1.35,factor)), out=[];
    for(let i=0;i<n;i++){const p=rng(st,'v'),lane=rng(st,'v')<.65?f.lane:1-f.lane;
      let type=p<.48?f.primary:p<.78?f.secondary:'foot';
      if(c==='air'&&i%3===2)type='wing';if(c==='armor'&&i%4===2)type='plate';if(c==='swarm'&&i%3!==0)type='swarm';
      if(f.boss&&i===n-1)type=f.boss;
      out.push({lane,type,at:i*(c==='rush'?.59:.82)*Math.max(.60,1-s.wave*.012)});
    }return out;
  }
  function start(s){
    if(s.phase!=='prep'||!countOn(s))return false;
    s.last=intel(s);const t=traits(s);s.phase='battle';
    s.b={time:0,queue:buildQueue(s),index:0,enemies:[],shots:[],events:[],fighters:s.units.filter(u=>u.pad>=0).map((u,i)=>({id:u.id,pad:u.pad,target:u.target,...stats(s,u,t),timer:.18*i,hits:0,damage:0,face:0,flash:0})),
      kills:0,leaks:0,laneLeaks:[0,0],repair:0,used:0,spell:0,healTimer:1,heroGold:0,heroHeals:0,wards:Number(has(s,'anchor'))+Number(s.doctrine==='ward'),slow:[0,0]};
    return true;
  }
  function spawn(s,q){
    const [hp,spd,ar,leak]=kinds[q.type],w=s.wave,hard=s.difficulty==='siege'?1.20:s.difficulty==='learn'?.8:1;
    const ramp=Math.max(0,w-3)*(s.difficulty==='learn'?.070:s.difficulty==='siege'?.37:.235);
    const base=(17+3.45*w+.37*w*w)*(1+ramp)*(w>12?1+.038*(w-12):1)*(s.sector==='caravan'?1.17:1)*(s.sector==='bog'&&q.type==='wing'?1.45:1);
    let path=route(q.lane,s.routes[q.lane],q.type==='wing');
    let e={id:s.b.index,type:q.type,lane:q.lane,path,travel:0,x:path.pts[0][0],y:path.pts[0][1],max:base*hp*hard,hp:base*hp*hard,
      speed:(44+Math.min(20,w*.8))*spd*(s.contract==='rush'?1.20:1)*(s.sector==='bog'&&q.type!=='wing'?.84:1)*(s.sector==='crosswind'?(q.lane===s.forecast.lane?1.24:.80):1)*(s.sector==='aurora'?1.10:1),
      armor:ar+(s.sector==='upland'?3:0)+(s.sector==='ruins'?5:0),leak,slow:0,marked:0};s.b.enemies.push(e);
  }
  function harm(e,damage,pen=0){let d=Math.min(e.hp,Math.max(1,damage-Math.max(0,e.armor-pen)));e.hp-=d;return d}
  function shoot(s,f,t){
    let b=s.b,h=byId[f.id],p=pads[f.pad],within=b.enemies.filter(e=>e.hp>0&&Math.hypot(e.x-p[0],e.y-p[1])<=f.range);
    if(!within.length)return false;
    const rank=e=>f.target==='strong'?e.hp:f.target==='weak'?-e.hp:f.target==='near'?-Math.hypot(e.x-p[0],e.y-p[1]):e.travel/e.path.total;
    within.sort((a,c)=>rank(c)-rank(a)||a.id-c.id);let e=within[0],roll=die(s,'combatRng');f.face=roll;f.flash=.42;
    const lucky=roll===6,crit=lucky?(has(s,'crown')?2.1:1.6):(.78+roll*.07), power=f.power*crit*(e.type==='wing'&&has(s,'quill')?1.55:1);
    let damage=0;
    function hit(target,mult){damage+=harm(target,power*mult*(target.marked>0?1.24:1)*(s.sector==='ruins'&&h.role==='pierce'?1.18:1),f.pen);if(h.role==='bind')target.slow=Math.max(target.slow,(f.synergy?2.4:1.5)+(has(s,'hourglass')?.8:0));}
    hit(e,f.id==='odin'&&e.hp/e.max>.70?1.35:f.id==='apollo'&&e.type==='wing'?1.40:f.id==='fox'&&e.slow>0?1.30:1);
    if(h.role==='blast'){const radius=f.synergy?65:44;for(const v of b.enemies)if(v!==e&&v.hp>0&&Math.hypot(v.x-e.x,v.y-e.y)<radius)hit(v,.68)}
    if(h.role==='bolt'&&((f.synergy&&roll>=4)||has(s,'chain')&&lucky)){const next=within.find(v=>v!==e&&v.hp>0);if(next)hit(next,.75)}
    if(h.role==='pierce'&&f.synergy&&e.max>100)damage+=harm(e,power*.42,99);
    if(lucky){
      if(f.id==='herc'){e.travel=Math.max(0,e.travel-45);placeAt(e)}
      if(f.id==='mermaid'&&b.heroHeals<2&&s.hp<maxHp(s)){s.hp++;b.heroHeals++}
      if(f.id==='guanyin'&&b.heroGold<2)b.heroGold++;
      if(f.id==='witch')e.marked=3;
      if(f.id==='snow')for(const v of within)if(Math.hypot(v.x-e.x,v.y-e.y)<58)v.slow=Math.max(v.slow,2);
      if(f.id==='monkey'||f.id==='guan'){let another=within.find(v=>v!==e&&v.hp>0);if(another)hit(another,f.id==='guan'?.85:.65)}
      if(f.id==='thor')for(const v of b.enemies)if(v.hp>0&&Math.hypot(v.x-e.x,v.y-e.y)<60)damage+=harm(v,power*.35,99);
    }
    if((t.f.tide||0)>=2&&roll>=((t.f.tide||0)>=3?4:5))e.slow=Math.max(e.slow,1.2);
    f.hits++;f.damage+=damage;b.shots.push({x:p[0],y:p[1],tx:e.x,ty:e.y,role:h.role,life:.21,crit:lucky});return true;
  }
  function command(s,i,action,lane=0){
    if(s.phase!=='battle'||!Number.isInteger(i)||!s.dice[i]||![0,1].includes(lane)||!['strike','frost','mend'].includes(action))return false;
    const n=s.dice[i],b=s.b,alive=b.enemies.filter(e=>e.hp>0&&e.lane===lane);
    if(action==='strike'&&!alive.length||action==='mend'&&s.hp>=maxHp(s))return false;
    s.dice[i]=0;b.used++;
    if(action==='strike'){let power=(18+8*n+s.wave*2)*(s.doctrine==='artillery'?1.35:1)*(has(s,'bell')?1.30:1);for(const e of alive)b.spell+=harm(e,power,99)}
    if(action==='frost')b.slow[lane]=Math.max(b.slow[lane],2+n*.65+(has(s,'hourglass')?1.5:0));
    if(action==='mend'){const v=Math.min(maxHp(s)-s.hp,1+Math.floor(n/2)+(has(s,'flask')?2:0));s.hp+=v;b.repair+=v}
    b.events.push({action,lane,life:.75});return true;
  }
  function finish(s){
    let b=s.b,live=s.hp>0,w=s.wave;
    const interest=Math.min(4,Math.floor(s.gold/5)), risk={calm:0,rush:4,armor:4,air:5,swarm:4,vow:b.used===0?6:0}[s.contract];
    const income=5+Math.floor(w/3)+interest+s.invest*2+risk+b.heroGold+(s.sector==='caravan'?3:0)+(s.doctrine==='trade'?2:0)+(has(s,'mint')?2:0)+(b.leaks===0&&has(s,'bastion')?1:0)+(has(s,'flask')?s.dice.filter(Boolean).length:0);
    const top=b.fighters.slice().sort((a,c)=>c.damage-a.damage)[0];
    s.totalKills+=b.kills;s.report={wave:w,kills:b.kills,leaks:b.leaks,laneLeaks:b.laneLeaks.slice(),income:live?income:0,interest,risk,top:top&&top.id,damage:top?Math.round(top.damage):0,spell:Math.round(b.spell),used:b.used};
    delete s.b;if(!live){s.phase='lost';return}
    s.gold+=income;if(has(s,'bastion')&&!b.leaks)s.hp=Math.min(maxHp(s),s.hp+1);
    if(w===12){s.phase='won';return}advance(s);
  }
  function advance(s){
    let w=s.wave;
    if(w%3===0&&s.relics.length<relics.length){s.draft=sample(s,'worldRng',relics.filter(k=>!has(s,k)),3);s.phase='draft';return}
    afterDraft(s);
  }
  function afterDraft(s){if(s.wave%4===0){s.paths=sample(s,'worldRng',sectors.filter(k=>k!==s.sector),2);s.phase='route';return}nextWave(s)}
  function choosePath(s,k){if(s.phase!=='route'||!s.paths.includes(k))return false;s.sector=k;s.paths=[];nextWave(s);return true}
  function nextWave(s){s.wave++;if(!s.locked)s.offers=market(s);else {s.locked=false;s.offers=s.offers.map(id=>id??market(s)[0])}
    s.phase='prep';prepare(s)}
  function chooseRelic(s,k){if(s.phase!=='draft'||!s.draft.includes(k))return false;s.relics.push(k);if(k==='bastion')s.hp+=5;s.draft=[];afterDraft(s);return true}
  function endless(s){if(s.phase!=='won')return false;advance(s);return true}
  function tick(s,dt=.1){
    if(s.phase!=='battle')return;const b=s.b;b.time+=dt;
    while(b.index<b.queue.length&&b.queue[b.index].at<=b.time){spawn(s,b.queue[b.index]);b.index++}
    b.shots=b.shots.filter(v=>(v.life-=dt)>0);b.events=b.events.filter(v=>(v.life-=dt)>0);
    for(let lane=0;lane<2;lane++)b.slow[lane]=Math.max(0,b.slow[lane]-dt);
    b.healTimer-=dt;
    if(b.healTimer<=0){b.healTimer+=1.8;for(const e of b.enemies.filter(e=>e.hp>0&&['medic','seer'].includes(e.type)))for(const v of b.enemies)if(v.hp>0&&v.lane===e.lane&&Math.abs(v.x-e.x)<82)v.hp=Math.min(v.max,v.hp+v.max*(e.type==='seer'?.07:.038))}
    const t=traits(s);
    for(const f of b.fighters){f.flash=Math.max(0,f.flash-dt);f.timer-=dt;if(f.timer<=0){if(shoot(s,f,t))f.timer=f.delay*(f.id==='fairy'&&f.face===6?.48:1);else f.timer=0}}
    const queens=b.enemies.filter(e=>e.hp>0&&e.type==='queen');
    b.enemies=b.enemies.filter(e=>{if(e.hp<=0){b.kills++;return false}
      e.slow=Math.max(0,e.slow-dt);e.marked=Math.max(0,e.marked-dt);const haste=queens.some(q=>q!==e&&q.lane===e.lane)?1.22:1;
      e.travel+=e.speed*dt*haste*(b.slow[e.lane]>0?.30:e.slow>0?(s.sector==='aurora'?.29:.57):1);placeAt(e);
      if(e.travel>=e.path.total){b.leaks++;b.laneLeaks[e.lane]++;if(b.wards)b.wards--;else s.hp=Math.max(0,s.hp-e.leak);return false}return true});
    if(s.hp<=0||b.index>=b.queue.length&&!b.enemies.length)finish(s);
  }
  return {heroes,byId,pads,goal,factions,roles,relics,contracts,sectors,targets,kinds,bosses,star,maxHp,create,route,buy,deploy,reserve,sell,specialize,shopRoll,finance,capCost,doctrine,traits,stats,intel,start,command,tick,chooseRelic,choosePath,endless,countOn,buildQueue};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=Rift;
