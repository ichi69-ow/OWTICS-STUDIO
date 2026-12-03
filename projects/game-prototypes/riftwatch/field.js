const Field=(()=>{
  const W=800,H=422, colors=['#ffbb70','#64dace'],roleColor={bolt:'#ffdd81',blast:'#ffa087',bind:'#94e9ec',pierce:'#dbaaff'};
  const sprites={};for(const [id,src] of Object.entries(ART)){let image=new Image();image.src=src;sprites[id]=image}
  const shape=(c,pts,fill,edge=null,w=1)=>{c.beginPath();pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.closePath();if(fill){c.fillStyle=fill;c.fill()}if(edge){c.lineWidth=w;c.strokeStyle=edge;c.stroke()}};
  function line(c,pts,color,width,dash=[]){c.save();c.beginPath();c.lineJoin='round';c.lineCap='round';c.setLineDash(dash);pts.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.strokeStyle=color;c.lineWidth=width;c.stroke();c.restore()}
  function ellipse(c,x,y,rx,ry,fill,stroke=null,w=1){c.beginPath();c.ellipse(x,y,rx,ry,0,0,Math.PI*2);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.lineWidth=w;c.strokeStyle=stroke;c.stroke()}}
  function label(c,str,x,y,color,size=12,align='center',bold=650){c.textAlign=align;c.textBaseline='middle';c.font=bold+' '+size+'px "Noto Sans KR","Malgun Gothic",sans-serif';c.fillStyle=color;c.fillText(str,x,y)}
  function fieldBase(s){
    const layer=document.createElement('canvas');layer.width=W*2;layer.height=H*2;const c=layer.getContext('2d');c.scale(2,2);
    let state=91237;const r=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/4294967296};
    const palette={upland:['#383936','#545444','#343b35'],bog:['#193c3e','#325249','#204344'],aurora:['#334853','#526b70','#2c4550'],ruins:['#393f3b','#5a574b','#38413f'],caravan:['#494333','#635c40','#424934'],crosswind:['#213935','#384b3e','#253b39']}[s.sector];
    const grass=c.createLinearGradient(0,0,790,420);grass.addColorStop(0,palette[0]);grass.addColorStop(.54,palette[1]);grass.addColorStop(1,palette[2]);c.fillStyle=grass;c.fillRect(0,0,W,H);
    for(let i=0;i<2500;i++){let x=r()*W,y=r()*H,sz=r()*5+1;c.fillStyle=i%2?'#c0dca00b':'#061c2517';c.fillRect(x,y,sz*2,1+r()*2)}
    function ridge(points,depth){shape(c,points.map(p=>[p[0],p[1]+depth]),'#172c31');shape(c,points,'#485748','#82907366',1.5);
      for(let i=0;i<points.length-1;i++){let [x,y]=points[i],[nx,ny]=points[i+1];if(nx>x){let shade=i%2?'#344443':'#293a3c';shape(c,[[x,y],[nx,ny],[nx,ny+depth*.68],[x,y+depth]],shade);line(c,[[x,y],[nx,ny]],'#a1b19370',1.3)}}}
    ridge([[-20,-20],[845,-20],[840,48],[714,34],[660,52],[605,37],[550,52],[476,27],[420,32],[345,18],[284,44],[227,25],[152,39],[91,26],[-20,42]],13);
    ridge([[-20,376],[48,363],[98,380],[158,355],[210,365],[278,381],[353,363],[430,380],[488,359],[553,371],[622,347],[674,361],[746,336],[830,345],[840,445],[-20,450]],17);
    const paths=[Rift.route(0,s.routes[0]).pts,Rift.route(1,s.routes[1]).pts];
    const away=(x,y)=>paths.every(pts=>pts.slice(1).every(([bx,by],i)=>{const [ax,ay]=pts[i],dx=bx-ax,dy=by-ay;const t=Math.min(1,Math.max(0,((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy)));return Math.hypot(x-ax-dx*t,y-ay-dy*t)>24}))&&Rift.pads.every(([px,py])=>Math.hypot(px-x,py-y)>28)&&Math.hypot(x-741,y-211)>50;
    function pine(x,y,z){ellipse(c,x+3*z,y+2*z,8*z,3*z,'#152d2b91');c.fillStyle='#574a36';c.fillRect(x-z,y-5*z,2*z,6*z);
      shape(c,[[x-8*z,y-3*z],[x-4*z,y-12*z],[x-6*z,y-11*z],[x,y-24*z],[x+6*z,y-12*z],[x+4*z,y-13*z],[x+8*z,y-3*z]],'#25443a');
      shape(c,[[x,y-24*z],[x-6*z,y-11*z],[x-3*z,y-12*z],[x-8*z,y-3*z],[x-1*z,y-6*z]],'#54715a');line(c,[[x-4*z,y-14*z],[x,y-23*z]],'#719072',.65)}
    let scenery=[];for(let i=0;i<540;i++){const x=r()*800,y=r()*430;if(away(x,y)&&(Math.sin(x*.023+y*.018)>.38||y<45||y>370))scenery.push([x,y,.42+r()*.69])}
    if(s.sector==='bog')for(let i=0;i<38;i++){let x=r()*785,y=r()*415;if(away(x,y)){ellipse(c,x,y,7+r()*15,2+r()*4,'#325753','#73978a70');line(c,[[x-4,y],[x+4,y]],'#a3c1ae66',.8)}}
    if(s.sector==='aurora')for(let i=0;i<190;i++){let x=r()*800,y=r()*420;if(away(x,y))ellipse(c,x,y,1+r()*6,1+r()*1.5,'#b7d0be55')}
    if(s.sector==='ruins'||s.sector==='upland')for(let i=0;i<38;i++){let x=r()*790,y=r()*410;if(away(x,y)){const h=5+r()*13;shape(c,[[x-3,y],[x-3,y-h],[x+1,y-h-3],[x+5,y-h],[x+4,y]],'#73796b','#929480',.7);line(c,[[x+1,y-h],[x+1,y]],'#48564b',1)}}
    if(s.sector==='caravan'||s.sector==='crosswind')for(let i=0;i<20;i++){let x=r()*790,y=r()*410;if(away(x,y)){line(c,[[x,y],[x,y-13]],'#bbaa75',1);shape(c,[[x,y-13],[x+9,y-11],[x,y-8]],s.sector==='caravan'?'#ccab62':'#90b4a3')}}
    scenery.sort((a,b)=>a[1]-b[1]);scenery.forEach(([x,y,z])=>pine(x,y,z));
    for(let i=0;i<190;i++){const x=r()*W,y=r()*H;if(away(x,y)){const z=2+r()*5;shape(c,[[x-z,y],[x-z*.4,y-z*.8],[x+z*.6,y-z*.58],[x+z,y],[x,y+z*.22]],'#657366');line(c,[[x-z*.7,y-z*.25],[x-z*.4,y-z*.8],[x+z*.4,y-z*.64]],'#8a9481',.7)}}
    paths.forEach(pts=>line(c,pts,'#182e2b',25));paths.forEach(pts=>line(c,pts,'#8c8064',21));paths.forEach(pts=>line(c,pts,'#574f40',17));
    paths.forEach((pts,l)=>{line(c,pts.map(([x,y])=>[x,y+(l?2:-2)]),colors[l]+'a8',1.8,[4,8]);
      const [x,y]=pts[0];ellipse(c,x+3,y,13,19,'#26342d',colors[l],2);label(c,l?'B':'A',x+3,y,colors[l],13)});
    return layer;
  }
  let cached='',bg;
  function drawCastle(c,s,t){
    const x=744,y=210;c.save();c.translate(x,y);ellipse(c,3,12,37,13,'#132927b0');
    shape(c,[[-36,5],[-26,-10],[3,-17],[29,-9],[38,4],[29,15],[-13,18]],'#57645b','#b5ba92',1.4);
    function tower(x,y,z){c.save();c.translate(x,y);c.scale(z,z);shape(c,[[-8,0],[-8,-27],[0,-30],[9,-26],[9,0],[1,4]],'#9b9c81','#353f39',1.3);shape(c,[[0,-30],[9,-26],[9,0],[0,4]],'#6e7869');
      shape(c,[[-12,-27],[0,-44],[13,-27],[1,-22]],'#76634c','#dbbc7f',1);line(c,[[0,-43],[0,-50]],'#f3ce77',1.4);c.fillStyle='#253435';c.fillRect(-4,-19,3,7);c.restore()}
    tower(-16,1,.73);tower(13,-3,.83);shape(c,[[-16,7],[-16,-12],[8,-18],[22,-10],[22,7],[2,13]],'#939985','#3d4940',1.1);tower(-2,5,1.11);tower(22,7,.64);
    const glow=.35+.15*Math.sin(t*2);ellipse(c,0,-41,13,14,'rgba(255,198,91,'+glow*.34+')');
    shape(c,[[0,-54],[5,-45],[0,-34],[-5,-45]],'#ffdf93','#fff1b9',1);c.restore();
    label(c,gT('core'),x,y+32,'#f0eacc',11);
  }
  function enemy(c,e,time){
    let x=e.x,y=e.y+(e.type==='wing'?-9:Math.sin(e.id+time*6)*1.4),boss=Rift.bosses.includes(e.type),z=boss?1.65:1;
    c.save();c.translate(x,y);c.scale(z,z);ellipse(c,1,3,8,3,'#11252590');
    const pal={foot:'#e39a81',run:'#ffc57c',swarm:'#eab9a0',plate:'#c5bbd3',wing:'#f0a9cb',medic:'#aaddac',ram:'#e3a6a3',queen:'#e5a7d7',seer:'#c6aceb'},col=pal[e.type];
    if(e.type==='wing'){shape(c,[[-12,-8],[-4,-4],[0,-7],[4,-4],[12,-8],[8,0],[1,4],[-8,0]],col,'#382d37',1.3)}
    else {let size=e.type==='swarm'?5:8;shape(c,[[-size,0],[-size+1,-7],[0,-11],[size,-7],[size,0],[1,4]],col,'#40383a',1.4);
      if(e.type==='plate'||e.type==='ram')shape(c,[[-6,-5],[1,-8],[7,-5],[6,0],[0,3]],'#7e8090');
      if(e.type==='medic'||e.type==='seer'){line(c,[[-3,-3],[3,-3]],'#315747',2);line(c,[[0,-6],[0,0]],'#315747',2)}
      else{line(c,[[1,-5],[4,-5]],'#423536',1.9)}
      if(boss)shape(c,[[-7,-11],[-7,-16],[-2,-13],[1,-18],[4,-13],[8,-16],[7,-10]],'#f4cf75')}
    if(e.slow>0)ellipse(c,0,2,9,4,null,'#9ae5f0',1);
    if(e.hp<e.max||boss){c.fillStyle='#152521';c.fillRect(-8,-17,16,2.4);c.fillStyle=boss?'#ffbb6c':'#e9a295';c.fillRect(-8,-17,16*Math.max(0,e.hp/e.max),2.4)}
    c.restore();
  }
  function draw(canvas,s,ui,t){
    const dpr=Math.min(2,window.devicePixelRatio||1);const px=Math.max(2,Math.round(canvas.clientWidth*dpr)),py=Math.round(px*H/W);
    if(canvas.width!==px||canvas.height!==py){canvas.width=px;canvas.height=py}
    const c=canvas.getContext('2d');c.setTransform(px/W,0,0,py/H,0,0);const key=s.sector+s.routes.join('-');if(key!==cached){cached=key;bg=fieldBase(s)}c.drawImage(bg,0,0,W,H);
    const focus=s.units.find(u=>u.id===ui.focus);if(focus&&focus.pad>=0&&ui.tab==='roster'){let [x,y]=Rift.pads[focus.pad];ellipse(c,x,y,Rift.stats(s,focus).range,Rift.stats(s,focus).range,'#b9edc20d','#d3f4be61',1)}
    const b=s.b;
    Rift.pads.forEach(([x,y],i)=>{let u=s.units.find(v=>v.pad===i),high=s.perches.includes(i),select=(ui.focus&&u?.id===ui.focus&&ui.tab==='roster')||ui.pad===i;
      let rim=select?'#ffe1a0':high?'#dce4b6':'#94a58f';
      shape(c,[[x-19,y-4],[x-10,y-13],[x+10,y-13],[x+19,y-4],[x+15,y+9],[x+4,y+14],[x-12,y+11]],'#2b3d35',rim,select?2.6:1.25);
      if(!u){label(c,'+',x,y-1,high?'#d6deb6':'#aec1a6',19);label(c,String(i+1),x+13,y+12,'#e2e6cd',8)}
      else {let f=b?.fighters.find(f=>f.id===u.id),im=sprites[u.id];
        if(im?.naturalWidth){let jump=f?.flash>.28?-2:0;c.drawImage(im,x-23,y-39+jump,46,46)}
        else label(c,gT(u.id).slice(0,1),x,y,'#f6e1a4',14);
        if(f?.flash>.16){label(c,String(f.face),x+17,y-31,f.face===6?'#ffe578':'#eef3de',12)}
        if(Rift.star(u)>1)label(c,'★'.repeat(Rift.star(u)),x,y+8,'#ffe496',9)}
    });
    drawCastle(c,s,t);
    if(b){for(const e of b.enemies)enemy(c,e,t);
      for(const shot of b.shots){c.save();c.globalAlpha=Math.min(1,shot.life*6);line(c,[[shot.x,shot.y-12],[shot.tx,shot.ty-4]],roleColor[shot.role],shot.crit?3:1.8);ellipse(c,shot.tx,shot.ty-4,(.23-shot.life)*20+2,(.23-shot.life)*18+2,null,roleColor[shot.role],1.5);c.restore()}
      for(const ev of b.events){if(ev.action==='mend')ellipse(c,744,204,30+(1-ev.life)*24,23,null,'#a2dfac',2);
        else{c.save();c.globalAlpha=ev.life*.66;line(c,Rift.route(ev.lane,s.routes[ev.lane]).pts,ev.action==='strike'?'#ffce6d':'#a3e4ff',5);c.restore()}}
    }
  }
  return {draw};
})();
