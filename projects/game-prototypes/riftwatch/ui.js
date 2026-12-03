(() => {
  'use strict';
  const E=Rift, $=id=>document.getElementById(id), SAVE='riftwatch.expedition.v1';
  const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const tint={sun:'#79623e',tide:'#426565',grove:'#53683f',forge:'#685671'};
  const icon={sun:'☀',tide:'≈',grove:'❧',forge:'◆',bolt:'↯',blast:'✷',bind:'❄',pierce:'➶'};
  const buttons=(a,v,body,cls='',disabled=false,title='')=>'<button type="button" class="'+cls+'" data-a="'+a+'" data-v="'+esc(v)+'" '+(disabled?'disabled ':'')+(title?'title="'+esc(title)+'"':'')+'>'+body+'</button>';
  const keyBtn=(a,v,k,cls='',disabled=false,title='')=>buttons(a,v,gT(k),cls,disabled,title);
  const chip=(v,cls='')=>'<span class="chip '+cls+'">'+v+'</span>';
  const entry=(name,body)=>'<div class="entry"><b>'+name+'</b><small>'+body+'</small></div>';
  const section=(title,body)=>'<div class="lineSection"><h3>'+gT(title)+'</h3>'+body+'</div>';
  const picture=(id)=>'<img alt="" src="'+ART[id]+'">';
  const enemyName=k=>gT(k==='swarm'?'swarm.enemy':k);
  const freshCode=()=>{const a=new Uint32Array(1);if(globalThis.crypto?.getRandomValues)crypto.getRandomValues(a);else a[0]=Date.now()%0xffffffff;return 'RW-'+a[0].toString(36).toUpperCase().padStart(6,'0')};
  const safeGet=key=>{try{return localStorage.getItem(key)}catch{return null}};
  const safePut=(key,v)=>{try{localStorage.setItem(key,v)}catch{/* Some file viewers disable storage. */}};
  function valid(obj){return obj?.version===1&&['prep','won','lost','draft','route'].includes(obj.phase)&&Array.isArray(obj.units)&&obj.units.every(u=>E.byId[u.id])&&Array.isArray(obj.offers)&&obj.forecast}
  let stored;try{stored=JSON.parse(safeGet(SAVE)||'null')}catch{}
  let s=valid(stored?.state)?stored.state:E.create(freshCode()), checkpoint=valid(stored?.checkpoint)?stored.checkpoint:null;
  let ui={tab:'market',focus:null,pad:-1,move:null,die:0,lane:0,speed:1,paused:false,sound:safeGet('riftwatch.sound')==='yes',modal:null,confirmSell:null};
  const cv=$('map'),dlg=$('dialog');
  let audio=null, toastTimer=0;
  function tone(freq=490){if(!ui.sound)return;try{audio||=new (window.AudioContext||window.webkitAudioContext)();if(audio.state==='suspended')audio.resume().catch(()=>{});let osc=audio.createOscillator(),g=audio.createGain();osc.type='sine';osc.frequency.setValueAtTime(freq,audio.currentTime);osc.frequency.exponentialRampToValueAtTime(freq*.82,audio.currentTime+.12);g.gain.setValueAtTime(.04,audio.currentTime);g.gain.exponentialRampToValueAtTime(.0001,audio.currentTime+.14);osc.connect(g);g.connect(audio.destination);osc.start();osc.stop(audio.currentTime+.15)}catch{}}
  function save(){if(s.phase!=='battle')safePut(SAVE,JSON.stringify({state:s,checkpoint}))}
  function notify(text){let el=$('toast');el.textContent=text;el.classList.add('toastOpen');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('toastOpen'),2200)}
  function phaseKey(){return {prep:'preparing',battle:'fighting',draft:'draft',route:'routePick',won:'won',lost:'lost'}[s.phase]}
  function head(){
    const meter=(k,val,cls='')=>'<div class="meter"><small>'+gT(k)+'</small><b class="'+cls+'">'+val+'</b></div>';
    $('meters').innerHTML=meter('wave',String(s.wave).padStart(2,'0')+'<em> / '+(s.wave>12?'∞':'12')+'</em>')+meter('hp',s.hp+'<em> / '+E.maxHp(s)+'</em>','health')+meter('gold','◈ '+s.gold,'gold')+meter('cap',E.countOn(s)+'<em> / '+s.cap+'</em>','mint');
    document.querySelector('h1').textContent=gT(s.sector);document.querySelector('.eyebrow span').textContent=gT('chapter',String(Math.ceil(s.wave/4)).padStart(2,'0'));$('phaseLabel').textContent='· '+gT(phaseKey());$('code').textContent='⌘ '+s.seed+'  ⧉';
    $('sound').textContent=(ui.sound?'♪':'♩')+' '+gT('sound')+' '+gT(ui.sound?'on':'off');
  }
  function mapTools(){
    $('maptools').innerHTML=buttons('speed','','×'+ui.speed)+(s.phase==='battle'?' '+keyBtn('pause','',ui.paused?'play':'pause'):'');
    $('routebar').innerHTML='<div class="routeButtons">'+s.routes.map((v,l)=>buttons('route',l,'<i class="'+(l?'south':'north')+'"></i>'+gT('gate'+l)+' · '+gT(v?'central':'outer')+' ⇄','routeBtn',s.phase!=='prep',gT('switchHelp'))).join('')+'</div><span class="mapnote">'+gT(ui.move?'pickPad':'phaseLegend')+'</span>';
    $('padkeys').innerHTML=E.pads.map(([x,y],i)=>{let u=s.units.find(u=>u.pad===i);let label=gT(s.perches.includes(i)?'highPad':'padShort',i+1)+' · '+(u?gT(u.id):gT('empty'));return '<button class="padkey" data-a="pad" data-v="'+i+'" style="left:'+x/8+'%;top:'+y/4.22+'%" aria-label="'+label+'" title="'+label+'"></button>'}).join('');
  }
  function scout(){
    const f=s.forecast,q=s.b?.queue??E.buildQueue(s),n=q.length,north=q.filter(e=>e.lane===0).length;
    $('scout').innerHTML='<div class="headrow"><h2><span class="ico">⌖</span> '+gT('scout')+'</h2>'+chip(gT('scoutLine',gT('gate'+f.lane),n),'hot')+'</div><div class="chips">'+chip(gT('primary')+' · '+enemyName(f.primary))+chip(gT('counter')+' · '+enemyName(f.secondary))+(f.boss?chip(gT('bossLine',enemyName(f.boss)),'hot'):'')+'</div><p>'+(s.wave===1?gT('scoutFirst'):gT('intel.'+(f.reason||'base')))+'</p><p><b class="mint">'+gT('sectorPlan')+'</b> · '+gT(s.sector+'.d')+'</p><details class="manifest"><summary>'+gT('pressure')+' · '+gT('laneCount',north,n-north)+'</summary><div class="chips">'+Object.keys(E.kinds).filter(k=>q.some(e=>e.type===k)).map(k=>chip(enemyName(k)+' ×'+q.filter(e=>e.type===k).length)).join('')+'</div></details>';
  }
  function orders(){
    const el=$('command');
    if(s.phase==='battle'){
      if(!s.dice[ui.die]){let i=s.dice.findIndex(Boolean);if(i!==-1)ui.die=i}
      const n=s.dice[ui.die]||0,used=!n,laneButtons=[0,1].map(l=>keyBtn('lane',l,'gate'+l,'laneBtn '+(l===ui.lane?'active':''))).join('');
      const effect={strike:gT('strike.d',Math.round((18+8*n+s.wave*2)*(s.doctrine==='artillery'?1.35:1)*(s.relics.includes('bell')?1.3:1))),frost:gT('frost.d',(2+n*.65+(s.relics.includes('hourglass')?1.5:0)).toFixed(1)),mend:gT('mend.d',1+Math.floor(n/2)+(s.relics.includes('flask')?2:0))};
      el.innerHTML='<div class="subrow"><h2>'+gT('tactics')+'</h2><small id="livecount"></small></div><div class="progressTrack"><i id="livebar"></i></div><div class="diceRow">'+s.dice.map((p,i)=>buttons('die',i,p?String(p):'×','deckBtn '+(ui.die===i&&p?'active':''),!p,p?gT('die',p):gT('used'))).join('') +laneButtons+'</div>'+(used?'<p>'+gT('emptyDie')+'</p>':'<div class="cmds">'+['strike','frost','mend'].map((k,i)=>buttons('cast',k,['ϟ ','❄ ','✚ '][i]+gT(k)+'<small>'+effect[k]+'</small>')).join('')+'</div>');live();return;
    }
    const prep=s.phase==='prep',label=prep?'start':s.phase==='draft'?'draft':phaseKey();
    const dice=prep?s.dice.filter(Boolean).map(n=>'<span class="dieTile">'+n+'</span>').join(' '):'';
    el.innerHTML='<div class="commandLayout"><div><div class="kicker">'+gT(prep?'comingWave':'lastWave')+' · '+String(s.wave).padStart(2,'0')+'</div><h2>'+gT(prep?(s.forecast.boss?'boss':'prepActions'):label)+'</h2><p>'+(prep?gT('firstDice')+' '+dice+' '+buttons('tab','logistics',gT(s.contract)+' ⇄','quickDeal',false,gT('prepDeal')):gT('kills')+' '+(s.report?.kills||0)+' · '+gT('leaks')+' '+(s.report?.leaks||0))+'</p></div>'+buttons(prep?'launch':'result','',gT(label)+'　›','launch',prep&&!E.countOn(s),gT('startHint'))+'</div>';
  }
  function live(){if(!s.b)return;const b=s.b;if($('livecount'))$('livecount').textContent=gT('readout',b.index,b.queue.length)+' · '+gT('kills')+' '+b.kills;if($('livebar'))$('livebar').style.width=(100*(b.kills+b.leaks)/b.queue.length)+'%'}
  function teamButton(u){return buttons('hero',u.id,picture(u.id)+'<span>'+gT(u.id)+'<small>'+('★'.repeat(E.star(u)))+' · '+(u.pad<0?gT('bench'):gT('padShort',u.pad+1))+'</small></span>','teamBtn '+(ui.focus===u.id?'active':''))}
  function lower(){
    const t=E.traits(s),synergy=[...E.factions,...E.roles].filter(k=>(t.f[k]||t.r[k]||0)>0).map(k=>{const n=t.f[k]||t.r[k];return '<span class="chip '+(n>=2?'good':'')+'" title="'+gT(k+'.d')+'">'+icon[k]+' '+gT(k)+' '+n+'/'+(E.factions.includes(k)&&n>=2?3:2)+'</span>'}).join('');
    $('lower').innerHTML='<div class="headrow"><h2>'+gT('roster')+'</h2><small>'+gT('mark',E.countOn(s),s.cap)+'</small></div><div class="team">'+s.units.map(teamButton).join('')+'</div><div class="lineSection"><div class="chips">'+synergy+'</div></div>';
  }
  function market(){
    const prep=s.phase==='prep';
    return '<div class="headrow"><h2>'+gT('marketHead')+'</h2><small>◈ '+s.gold+'</small></div><div class="list shoplist">'+s.offers.map((id,i)=>{if(!id)return buttons('buy',i,'✓ '+gT('sold'),'heroCard blank',true);
      const h=E.byId[id],own=s.units.find(u=>u.id===id);return buttons('buy',i,'<span class="portrait" style="--tint:'+tint[h.faction]+'">'+picture(id)+'</span><span class="body"><b>'+gT(id)+'</b><small>'+icon[h.faction]+' '+gT(h.faction)+' · '+gT(h.role)+(own?' · '+own.copies+'/9':'')+'</small></span><span class="price">◈ '+h.cost+'</span>','heroCard',!prep||s.gold<h.cost||own?.copies>=9,gT('roleStats',h.damage,h.range)+' · '+gT(h.role+'.d'))}).join('')+'</div><div class="shopFoot"><div class="actions">'+buttons('roll','','↻ '+gT('roll')+'　◈ 2','',!prep||s.gold<2)+keyBtn('lock','',s.locked?'unlock':'lock',s.locked?'active':'',!prep,gT('lockTip'))+'</div><p class="introHint">'+gT('shopTip')+'</p></div>';
  }
  function roster(){
    const u=s.units.find(u=>u.id===ui.focus);
    if(!u)return '<div class="headrow"><h2>'+gT('selectHero')+'</h2></div><p>'+gT('selectHeroTip')+'</p><div class="team lineSection">'+s.units.map(teamButton).join('')+'</div>';
    const h=E.byId[u.id],st=E.stats(s,u),disabled=s.phase!=='prep';
    const specButton=k=>buttons('spec',k,'<b>'+gT(k+'Spec')+'　◈ 5</b><small>'+gT(k+'Desc')+'</small>','choice',disabled||s.gold<5);
    return '<div class="headrow"><small>'+gT('selectHero')+'</small>'+keyBtn('back','','back','quiet')+'</div><div class="detailHero">'+picture(u.id)+'<div><small class="gold">'+('★'.repeat(E.star(u)))+' · '+gT('copies',u.copies)+'</small><h2>'+gT(u.id)+'</h2><div class="pills">'+chip(gT(h.faction))+chip(gT(h.role))+'</div></div></div><div class="tally"><span>'+gT('power')+' '+Math.round(st.power)+'</span><span>'+gT('range')+' '+st.range+'</span><span>'+gT('sec',st.delay.toFixed(2))+'</span></div><p>'+gT(h.role+'.d')+'</p><p class="introHint"><b class="gold">'+gT('unique')+'</b> · '+gT(u.id+'.sig')+'</p>'+section('target','<div class="actions">'+E.targets.map(k=>keyBtn('target',k,k,k===u.target?'active':'',disabled)).join('')+'</div>')+section('special',u.spec?chip(gT(u.spec+'Spec')+' · '+gT(u.spec+'Desc'),'good'):'<div class="compareGrid">'+specButton('power')+specButton('reach')+'</div>')+section('formation','<div class="actions">'+keyBtn('move','',ui.move?'moveCancel':'move',ui.move?'active':'',disabled)+keyBtn('bench','','toBench','',disabled||u.pad<0)+keyBtn('sell','',ui.confirmSell===u.id?'cancel':'sell','dangerBtn',disabled||s.units.length<2)+'</div>'+(ui.confirmSell===u.id?buttons('sellok',u.id,gT('sellConfirm',gT(u.id),Math.max(1,Math.floor(u.spent*.65))),'choice dangerBtn'):'')+(ui.move?'<p>'+gT('pickPad')+'</p>':''));
  }
  function logistics(){
    const dis=s.phase!=='prep';
    const choice=(a,k,selected,disabled)=>buttons(a,k,'<b>'+gT(k)+'</b><small>'+gT(k+'.d')+'</small>','choice '+(selected?'active':''),disabled);
    return '<div class="headrow"><h2>'+gT('logistics')+'</h2><small>'+gT('bank',Math.min(4,Math.floor(s.gold/5)))+'</small></div>'+section('contract','<p>'+gT('contractTip')+'</p>'+s.contracts.map(k=>choice('contract',k,k===s.contract,dis)).join(''))+
      section('income','<p>'+gT('savedGold')+'</p><div class="actions">'+buttons('finance','cap',gT('capUp')+'　◈ '+E.capCost(s),'',dis||s.cap>=9||s.gold<E.capCost(s))+buttons('finance','invest',gT('invest')+' '+s.invest+'/4　◈ 6','',dis||s.invest>=4||s.gold<6,gT('invest.d'))+buttons('finance','repair',gT('repair')+' +5　◈ 4','',dis||s.gold<4||s.hp>=E.maxHp(s))+'</div><p class="introHint">'+gT('invest.d')+'</p>')+
      section('doctrine',(s.wave===1?'<p>'+gT('doctrineTip')+'</p>':'')+(s.wave===1?['artillery','ward','trade']:[s.doctrine]).map(k=>choice('doctrine',k,k===s.doctrine,dis||s.wave!==1)).join(''))+section('relics',s.relics.length?s.relics.map(k=>entry(gT(k),gT(k+'.d'))).join(''):'<p>'+gT('noRelic')+'</p>');
  }
  function report(){const r=s.report;if(!r)return '<p>'+gT('noReport')+'</p>';return '<div class="chips">'+chip(gT('kills')+' '+r.kills)+chip(gT('leaks')+' '+r.leaks)+chip(gT('reward')+' ◈ '+r.income,'good')+'</div>'+entry(gT('mvp')+' · '+(r.top?gT(r.top):'—'),gT('heroDamage',r.damage)+' · '+gT('strike')+' '+r.spell)+entry(gT('history')+' '+r.wave,gT('gate0')+' '+r.laneLeaks[0]+' · '+gT('gate1')+' '+r.laneLeaks[1]+' · '+gT('bank',r.interest)+' · '+gT('contract')+' +'+r.risk)}
  function codex(){return '<div class="headrow"><h2>'+gT('guide')+'</h2>'+keyBtn('help','','help','quiet')+'</div>'+section('report',report())+section('formation','<p>'+gT('synergyHelp')+'</p>'+[...E.factions,...E.roles].map(k=>entry(icon[k]+' '+gT(k),gT(k+'.d'))).join(''))+section('codexHeroes',E.heroes.map(h=>entry(gT(h.id)+' · '+gT(h.faction)+' / '+gT(h.role),'◈ '+h.cost+' · '+gT('roleStats',h.damage,h.range)+' · '+gT(h.id+'.sig'))).join(''))+section('codexEnemies',Object.keys(E.kinds).map(k=>entry(enemyName(k),gT(k==='swarm'?'swarm.enemy.d':k+'.d'))).join(''))}
  const tabs=['market','roster','logistics','codex'];
  function side(){const el=$('panel');$('tabs').innerHTML=tabs.map(k=>keyBtn('tab',k,k,ui.tab===k?'active':'')).join('');el.innerHTML=({market,roster,logistics,codex}[ui.tab])()}
  function render(){head();mapTools();scout();orders();lower();side();Field.draw(cv,s,ui,performance.now()/1000)}
  function modal(which){
    ui.modal=which;const close=buttons('close','','✕','quiet',false,gT('close'));let html='';
    if(which==='help'){html='<div class="modalhead"><h2>'+gT('help')+'</h2>'+close+'</div><div class="guideRows">'+[1,2,3,4,5,6].map(i=>entry(gT('help'+i),gT('help'+i+'.d')+(i===5?' '+gT('routeHelp'):''))).join('')+'</div><div class="actions">'+keyBtn('close','','continue','primary')+'</div>'}
    if(which==='settings'){html='<div class="modalhead"><h2>'+gT('new')+'</h2>'+close+'</div><p>'+gT('seedHint')+'</p><label for="seedInput">'+gT('seed')+'</label><div class="inlineForm"><input id="seedInput" maxlength="40" value="'+esc(s.seed)+'">'+keyBtn('random','','rng')+'</div><label for="difficulty">'+gT('difficulty')+'</label><select id="difficulty">'+['learn','standard','siege'].map(k=>'<option value="'+k+'" '+(s.difficulty===k?'selected':'')+'>'+gT(k)+'</option>').join('')+'</select><p class="introHint">'+gT('levelHelp')+'</p><p class="introHint warn">'+gT('replace')+'</p><div class="actions">'+keyBtn('newrun','','confirm','primary')+keyBtn('close','','cancel')+'</div>'}
    if(which==='result'&&s.phase==='route'){html='<div class="modalhead"><h2>'+gT('routePick')+'</h2>'+close+'</div><p>'+gT('routeTip')+'</p>'+s.paths.map(k=>buttons('path',k,'<b>⌖ '+gT(k)+'</b><small>'+gT(k+'.d')+'</small>','choice')).join('')+section('report',report())}
    if(which==='result'&&s.phase==='draft'){html='<div class="modalhead"><div><small class="modalTop">'+gT('draftTag')+' · '+s.wave+'</small><h2>'+gT('draft')+'</h2></div>'+close+'</div><p>'+gT('draftTip')+'</p>'+s.draft.map(k=>buttons('relic',k,'<b>✧ '+gT(k)+'</b><small>'+gT(k+'.d')+'</small>','choice')).join('')+section('report',report())}
    if(which==='result'&&['won','lost'].includes(s.phase)){let win=s.phase==='won';html='<div class="modalhead"><small class="modalTop">'+gT('headerwave',s.wave)+'</small>'+close+'</div><div class="result"><div class="sigil">'+(win?'✦':'◇')+'</div><h2>'+gT(win?'won':'lost')+'</h2><p>'+gT(win?'wonMsg':'lostMsg',...s.report.laneLeaks)+'</p></div>'+section('report',report())+'<div class="actions">'+(win?keyBtn('endless','','resume','primary'):checkpoint?keyBtn('rewind','','rewind','primary'):'')+keyBtn('repeat','','restart')+keyBtn('settings','','new')+'</div>'}
    if(!html)return;$('dialogBody').innerHTML=html;if(!dlg.open)dlg.showModal();
  }
  function closeModal(){ui.modal=null;if(dlg.open)dlg.close()}
  function chooseHero(id){ui.focus=id;ui.tab='roster';ui.pad=-1;ui.move=null;ui.confirmSell=null}
  function launch(){
    if(s.phase!=='prep'||!E.countOn(s)){notify(gT('noDeploy'));return}
    checkpoint=JSON.parse(JSON.stringify(s));save();E.start(s);ui.paused=false;ui.die=0;ui.lane=s.forecast.lane;ui.move=null;tone(330);
  }
  function reset(seed,difficulty){closeModal();s=E.create(seed,difficulty);checkpoint=null;ui.tab='market';ui.focus=null;ui.move=null;ui.pad=-1;ui.confirmSell=null;ui.paused=false;save();render()}
  function handle(a,v){
    const prep=s.phase==='prep',u=s.units.find(u=>u.id===ui.focus);let changed=false;
    switch(a){
      case 'help':case 'settings':case 'result':modal(a);return;
      case 'close':closeModal();return;
      case 'sound':ui.sound=!ui.sound;safePut('riftwatch.sound',ui.sound?'yes':'no');tone(550);break;
      case 'random':$('seedInput').value=freshCode();return;
      case 'newrun':reset($('seedInput').value,$('difficulty').value);return;
      case 'repeat':reset(s.seed,s.difficulty);return;
      case 'rewind':if(s.phase==='lost'&&checkpoint){s=JSON.parse(JSON.stringify(checkpoint));closeModal();ui.tab='market';ui.focus=null;ui.move=null;ui.pad=-1;ui.paused=false;changed=true}break;
      case 'copy':if(navigator.clipboard?.writeText){navigator.clipboard.writeText(s.seed).then(()=>notify(gT('copied'))).catch(()=>notify(gT('seedManual',s.seed)))}else notify(gT('seedManual',s.seed));return;
      case 'tab':ui.tab=v;ui.move=null;ui.confirmSell=null;break;
      case 'hero':chooseHero(v);break;
      case 'back':ui.focus=null;ui.move=null;break;
      case 'pad':{let p=Number(v),other=s.units.find(t=>t.pad===p);
        if(ui.move&&prep){if(E.deploy(s,ui.move,p)){ui.move=null;changed=true;notify(gT('swapped'))}else notify(gT('noRoom'))}
        else if(other)chooseHero(other.id);
        else if(prep){ui.pad=p;ui.tab='market';ui.focus=null;notify(gT('selectedPad',p+1))}break}
      case 'move':if(prep&&u){ui.move=ui.move?null:u.id;if(ui.move)notify(gT('pickPad'))}break;
      case 'bench':if(u)changed=E.reserve(s,u.id);break;
      case 'sell':ui.confirmSell=ui.confirmSell?null:ui.focus;break;
      case 'sellok':if(v===ui.confirmSell&&E.sell(s,v)){changed=true;ui.focus=null;ui.confirmSell=null}break;
      case 'target':if(prep&&u&&E.targets.includes(v)){u.target=v;changed=true}break;
      case 'spec':if(u)changed=E.specialize(s,u.id,v);break;
      case 'route':if(prep){s.routes[+v]=!s.routes[+v];changed=true}break;
      case 'buy':{let i=+v,id=s.offers[i],prior=s.units.find(u=>u.id===id),old=prior?E.star(prior):0;if(E.buy(s,i,ui.pad)){changed=true;ui.pad=-1;const now=E.star(s.units.find(u=>u.id===id));notify(gT(now>1&&now>old?'upStar':'picked',gT(id)));tone(now>old&&old>0?785:523)}break}
      case 'roll':changed=E.shopRoll(s);break;
      case 'lock':if(prep){s.locked=!s.locked;changed=true}break;
      case 'finance':changed=E.finance(s,v);break;
      case 'contract':if(prep&&s.contracts.includes(v)){s.contract=v;changed=true}break;
      case 'doctrine':changed=E.doctrine(s,v);break;
      case 'launch':launch();break;
      case 'speed':ui.speed=ui.speed===1?2:ui.speed===2?3:1;break;
      case 'pause':if(s.b)ui.paused=!ui.paused;break;
      case 'lane':ui.lane=+v;break;
      case 'die':ui.die=+v;break;
      case 'cast':{let n=s.dice[ui.die];if(E.command(s,ui.die,v,ui.lane)){tone(v==='strike'?700:430);notify(gT('commandDone',gT(v),n))}else notify(gT(v==='mend'?'fullHp':'noTarget'));break}
      case 'relic':if(E.chooseRelic(s,v)){closeModal();changed=true;ui.tab='market';tone(660);if(s.phase==='route')modal('result')}break;
      case 'path':if(E.choosePath(s,v)){closeModal();changed=true;ui.tab='market';tone(540)}break;
      case 'endless':if(E.endless(s)){closeModal();changed=true;if(['draft','route'].includes(s.phase))modal('result')}break;
      default:return;
    }
    if(changed)save();render();
    if(matchMedia('(max-width:720px)').matches){if(a==='move'&&ui.move)cv.scrollIntoView({block:'center'});else if(a==='hero'||a==='pad'&&v!==''&&ui.tab==='roster'&&!changed||a==='tab'&&v==='logistics')$('tabs').scrollIntoView({block:'start'})}
  }
  document.querySelectorAll('[data-i]').forEach(el=>el.textContent=gT(el.dataset.i));document.title=gT('title')+' · Riftwatch';cv.setAttribute('aria-label',gT('boardLabel'));
  document.addEventListener('click',e=>{const b=e.target.closest('button[data-a]');if(b&&!b.disabled)handle(b.dataset.a,b.dataset.v)});
  dlg.addEventListener('close',()=>{if(!dlg.open)ui.modal=null});
  document.addEventListener('keydown',e=>{if(dlg.open||e.repeat||/INPUT|SELECT|TEXTAREA|BUTTON/.test(e.target.tagName))return;
    if(e.code==='Space'){e.preventDefault();if(s.phase==='prep')handle('launch');else if(s.b)handle('pause')}
    if(e.key==='Escape'&&ui.move){ui.move=null;render()}
  });
  let prev=0,bank=0,hud=0,lastPaint=0;
  function frame(ms){const elapsed=prev?Math.min(.25,(ms-prev)/1000):0;prev=ms;
    if(s.phase==='battle'&&!ui.paused&&!dlg.open&&!document.hidden){bank+=elapsed*ui.speed;while(bank>=.05&&s.phase==='battle'){E.tick(s,.05);bank-=.05}
      if(s.phase!=='battle'){bank=0;save();ui.tab='market';ui.focus=null;ui.pad=-1;tone(s.phase==='lost'?180:650);render();if(s.phase==='prep'){notify(gT('waveClear',s.report.wave,s.report.kills,s.report.leaks,s.report.income))}else modal('result')}
      else if(ms-hud>200){head();live();hud=ms}
    }else bank=0;
    if(!document.hidden&&ms-lastPaint>(s.b?28:160)){Field.draw(cv,s,ui,ms/1000);lastPaint=ms}requestAnimationFrame(frame);
  }
  render();if(['won','lost','draft','route'].includes(s.phase))modal('result');if(!valid(stored?.state))save();requestAnimationFrame(frame);
})();
