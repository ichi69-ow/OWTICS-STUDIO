"""
재사용 컴포넌트 — 영웅 상세추이 hover 팝업 (시즌 오버레이 규칙)
  · 마우스오버 = 메타지수 그래프. X축 = 시즌 시작 후 경과일(Day).
  · 이번 시즌 Day1~제작시점 = 색깔선(빨강), 지난 시즌 Day1~동일 Day = 회색선. 하나의 차트에 겹침.
  · 트렌드 메타는 밴 제외:  meta = (픽 + (승-50)*3) * 0.5 + 17
  · HTREND 구조: {tierKey: {heroKey: {'role', 'cur':[m..], 'prev':[m..]|null, 'last':{p,w,b,m}}}}
사용법:
  import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  from hero_popup import POPUP_CSS, POPUP_HTML, popup_js, collect_seasons, CUR_START, PREV_START
  · <style>에 POPUP_CSS, <script> 앞에 POPUP_HTML, <script> 안에 popup_js(htrend_json)
  · 티어탭 없으면 window.HPOP_TIER='all', HTREND={'all':{...}}
  · Korea 처럼 지난 시즌이 없으면 prev_start=None → 회색선 없이 이번 시즌만
"""
import datetime
from collections import defaultdict

def _interp(a):
    """내부 빈 구간 선형보간 (앞/뒤 결측은 유지). None 리스트 입력이면 그대로."""
    if not a: return a
    b=list(a); idx=[i for i,v in enumerate(b) if v is not None]
    for k in range(len(idx)-1):
        i0,i1=idx[k],idx[k+1]
        if i1-i0>1:
            v0,v1=b[i0],b[i1]
            for j in range(i0+1,i1): b[j]=round(v0+(v1-v0)*(j-i0)/(i1-i0),1)
    return b

# 시즌 시작일 (경계는 memory 참조)
CUR_START = '2026-08-12'   # S26:4 (신캐 디몬)
PREV_START = '2026-06-17'  # S26:3 (신캐 시온)

def _latest(conn, region):
    return str(conn.execute(
        f"SELECT MAX(crawled_at::DATE) FROM hero_rates_global "
        f"WHERE region='{region}' AND game_mode IN ('1','2')").fetchone()[0])

def collect_seasons(conn, region, tier_sql, cur_start=CUR_START, prev_start=PREV_START,
                    key_map=None, latest=None, prev_region=None, prev_key_map=None,
                    alt_region=None, alt_key_map=None, alt_start=None):
    """시즌 경과일 정렬 메타 오버레이.
       {heroKey: {'role','cur':[m..N],'prev':[m..N]|None,'alt':[m..N]|None,'last':{p,w,b,m}}}
       prev_region: 지난 시즌 선을 다른 서버에서(예 한국=아시아 전시즌). prev_key_map: 그 서버 영웅명 매핑.
       alt_region: 제3의 선(예 한국 팝업에 아시아 현시즌). alt_start 미지정 시 cur_start(이번시즌) 동일."""
    prev_region = prev_region or region
    prev_key_map = prev_key_map if prev_key_map is not None else key_map
    alt_start = alt_start or cur_start
    alt_key_map = alt_key_map if alt_key_map is not None else key_map
    if latest is None:
        latest = _latest(conn, region)
    cs = datetime.date.fromisoformat(cur_start)
    L = datetime.date.fromisoformat(latest)
    N = max((L - cs).days + 1, 1)

    def fetch_build(start, rgn, kmap):
        s = datetime.date.fromisoformat(start)
        end = str(s + datetime.timedelta(days=N - 1))
        rows = conn.execute(f"""
            SELECT hero_name, hero_role, crawled_at::DATE d,
                   AVG(pick_rate) p, AVG(win_rate) w, COALESCE(AVG(ban_rate),0) b
            FROM hero_rates_global
            WHERE input='PC' AND region='{rgn}' AND game_mode IN ('1','2')
              AND tier IN ({tier_sql})
              AND crawled_at::DATE >= '{start}' AND crawled_at::DATE <= '{end}'
            GROUP BY hero_name, hero_role, d
        """).fetchall()
        hero = {}
        for n, role, d, p, w, b in rows:
            if p is None or w is None:
                continue
            k = kmap(n) if kmap else n
            e = hero.setdefault(k, {'role': role, 'arr': [None] * N, 'raw': [None] * N})
            day = (d - s).days
            if 0 <= day < N:
                e['arr'][day] = round((p + (w - 50) * 3) * 0.5 + 17, 1)   # 밴 제외
                e['raw'][day] = {'p': round(p, 1), 'w': round(w, 1), 'b': round(b, 1)}
        return hero

    cur = fetch_build(cur_start, region, key_map)
    prev = fetch_build(prev_start, prev_region, prev_key_map) if prev_start else {}
    alt = fetch_build(alt_start, alt_region, alt_key_map) if alt_region else {}

    out = {}
    for k, e in cur.items():
        raws = [r for r in e['raw'] if r]
        tail = raws[-7:] if raws else []
        if tail:
            p = round(sum(r['p'] for r in tail) / len(tail), 1)
            w = round(sum(r['w'] for r in tail) / len(tail), 1)
            b = round(sum(r['b'] for r in tail) / len(tail), 1)
            m = round((p + (w - 50) * 3 + b * 0.3) * 0.5 + 17, 1)   # 헤더는 밴 포함(표와 동일)
            last = {'p': p, 'w': w, 'b': b, 'm': m}
        else:
            last = {'p': None, 'w': None, 'b': None, 'm': None}
        pv = prev.get(k, {}).get('arr') if prev else None
        if pv is not None and not any(v is not None for v in pv):
            pv = None
        av = alt.get(k, {}).get('arr') if alt else None
        if av is not None and not any(v is not None for v in av):
            av = None
        out[k] = {'role': e['role'], 'cur': _interp(e['arr']),           # 빈 날짜 선형보간
                  'prev': _interp(pv) if pv else None,
                  'alt': _interp(av) if av else None, 'last': last}
    return out

# ── 하위호환: 옛 collect_trend 호출부가 남아있으면 시즌 오버레이로 대체 ──
def collect_trend(conn, region, tier_sql, frm=None, to=None, key_map=None):
    return collect_seasons(conn, region, tier_sql, key_map=key_map)

POPUP_CSS = """
#hpop{display:none;position:fixed;width:560px;background:#0c1525;border:1px solid #253550;border-radius:14px;padding:16px 18px;z-index:99999;box-shadow:0 14px 46px rgba(0,0,0,.72);pointer-events:none}
#hpop .hph{display:flex;align-items:center;gap:8px;margin-bottom:8px}
#hpop .hph img{width:46px;height:46px;border-radius:9px;border:2px solid #1e3050}
#hpop .hph b{font-size:20px;font-weight:800;color:#f1f5f9}
#hpop .hph .rl{font-size:13px;color:#64748b}
#hpop .hph .cur{margin-left:auto;font-size:14.5px;color:#cbd5e1;text-align:right;line-height:1.45}
#hpop .hph .cur b{font-size:19px;color:#fbbf24}
#hpop canvas{width:524px;height:224px;display:block}
#hpop .lg{display:flex;gap:16px;justify-content:center;font-size:13px;color:#94a3b8;margin-top:8px}
#hpop .lg span{display:inline-flex;align-items:center;gap:3px}
#hpop .lg i{width:20px;height:4px;border-radius:2px;display:inline-block}
#hpop .note{font-size:12px;color:#475569;text-align:center;margin-top:5px}
#hpop-patch{margin-top:7px;padding-top:7px;border-top:1px solid #1e293b;text-align:left}
#hpop-patch .pt-h{font-size:13px;font-weight:800;color:#93a4bd;margin-bottom:5px}
#hpop-patch .pt-row{display:flex;gap:6px;align-items:baseline;font-size:12.5px;margin-bottom:4px;line-height:1.45}
#hpop-patch .pt-d{color:#64748b;font-weight:700;flex-shrink:0}
#hpop-patch .pt-tag{color:#fff;font-weight:800;font-size:11px;padding:1px 6px;border-radius:4px;flex-shrink:0}
#hpop-patch .pt-c{color:#cbd5e1}
"""

POPUP_HTML = """
<div id="hpop">
  <div class="hph"><img id="hpop-ic" src=""><b id="hpop-nm"></b><span class="rl" id="hpop-rl"></span>
    <span class="cur" id="hpop-cur"></span></div>
  <canvas id="hpop-cv"></canvas>
  <div class="lg"><span><i style="background:#f26d6d"></i><span id="hpop-lgcur-t">이번 시즌</span></span>
    <span id="hpop-lgalt"><i style="background:#63b3ed"></i><span id="hpop-lgalt-t">아시아 현시즌</span></span>
    <span id="hpop-lgprev"><i style="background:#7b8aa0"></i><span id="hpop-lgprev-t">지난 시즌</span></span></div>
  <div class="note" id="hpop-note"></div>
  <div id="hpop-patch" style="display:none"></div>
</div>
"""

def popup_js(htrend_json, patch_setter=''):
    return patch_setter + """
const HTREND = __HTREND__;
window.HPOP_TIER = window.HPOP_TIER || Object.keys(HTREND)[0];
function _hpEl(id){return document.getElementById(id);}
function hpShow(key,e,iconSrc){
  const h=(HTREND[window.HPOP_TIER]||{})[key];
  const pop=_hpEl('hpop');
  if(!h||!h.cur||!h.cur.some(v=>v!=null)){ pop.style.display='none'; return; }
  _hpEl('hpop-ic').src=iconSrc||''; _hpEl('hpop-ic').style.display=iconSrc?'block':'none';
  _hpEl('hpop-nm').textContent=key;
  const RK={DAMAGE:'딜러',TANK:'탱커',SUPPORT:'서포터'};
  _hpEl('hpop-rl').textContent=RK[h.role]||h.role||'';
  const L=h.last||{};
  _hpEl('hpop-cur').innerHTML = (L.m!=null)?`메타 <b>${L.m}</b><br>픽${L.p}·승${L.w}·밴${L.b}`:'';
  const CL=window.HPOP_CURLABEL||'이번 시즌',AL=window.HPOP_ALTLABEL||'아시아 현시즌',PL=window.HPOP_PREVLABEL||'지난 시즌';
  _hpEl('hpop-lgcur-t').textContent = CL;
  _hpEl('hpop-lgalt').style.display = h.alt? 'inline-flex':'none';
  _hpEl('hpop-lgalt-t').textContent = AL;
  _hpEl('hpop-lgprev').style.display = h.prev? 'inline-flex':'none';
  _hpEl('hpop-lgprev-t').textContent = PL;
  const parts=[CL]; if(h.alt)parts.push(AL); if(h.prev)parts.push(PL);
  _hpEl('hpop-note').textContent = `메타지수(밴제외) · Day1~${h.cur.length} · ${parts.join(' vs ')}`;
  // 🔧 최근 패치 요약
  const PN=(window.HPOP_PATCHNOTES||{})[key], pe=_hpEl('hpop-patch');
  if(pe){ if(PN&&PN.length){const TG={buff:['버프','#3b82f6'],nerf:['너프','#ef4444'],rework:['리워크','#64748b'],adjust:['조정','#64748b']};
      pe.innerHTML='<div class="pt-h">🔧 최근 패치</div>'+PN.slice(0,2).map(p=>{const t=TG[p.tag]||TG.adjust;
        return `<div class="pt-row"><span class="pt-d">${p.d}</span><span class="pt-tag" style="background:${t[1]}">${t[0]}</span><span class="pt-c">${p.c.slice(0,3).join(' · ')}</span></div>`;}).join('');
      pe.style.display='block';
    } else pe.style.display='none'; }
  hpDraw(h.cur,h.prev,h.alt);
  pop.style.display='block'; hpMove(e);
}
function hpDraw(cur,prev,alt){
  const cv=_hpEl('hpop-cv'),W=524,H=224,dpr=window.devicePixelRatio||1;
  cv.width=W*dpr;cv.height=H*dpr;const x=cv.getContext('2d');x.setTransform(dpr,0,0,dpr,0,0);
  x.clearRect(0,0,W,H);x.fillStyle='#070e1c';x.fillRect(0,0,W,H);
  const pad={l:38,r:14,t:14,b:26},N=cur.length;
  const series=[];
  if(prev) series.push({arr:prev,col:'#7b8aa0',w:2.4,dash:[]});   // 전시즌 = 실선(회색)
  if(alt) series.push({arr:alt,col:'#63b3ed',w:2.4,dash:[]});     // 아시아 현시즌 = 실선(파랑)
  series.push({arr:cur,col:'#f26d6d',w:3.4,dash:[]});             // 이번시즌(한국) = 실선(빨강)
  let vs=[];series.forEach(s=>s.arr.forEach(v=>{if(v!=null)vs.push(v)}));
  if(!vs.length)return;
  let mn=Math.floor(Math.min(...vs)-2),mx=Math.ceil(Math.max(...vs)+2);
  const xP=i=>pad.l+(i/(N-1||1))*(W-pad.l-pad.r),yP=v=>pad.t+(1-(v-mn)/(mx-mn||1))*(H-pad.t-pad.b);
  const step=(mx-mn)<=20?5:10;x.font='12px sans-serif';
  for(let v=Math.ceil(mn/step)*step;v<=mx;v+=step){const y=yP(v);
    x.strokeStyle='rgba(255,255,255,.05)';x.beginPath();x.moveTo(pad.l,y);x.lineTo(W-pad.r,y);x.stroke();
    x.fillStyle='#3a4a63';x.textAlign='right';x.fillText(v,pad.l-3,y+3);}
  series.forEach(s=>{x.strokeStyle=s.col;x.lineWidth=s.w;x.lineJoin='round';x.setLineDash(s.dash);
    x.beginPath();let pen=false;
    s.arr.forEach((v,i)=>{if(v==null){pen=false;return;}const X=xP(i),Y=yP(v);
      if(!pen){x.moveTo(X,Y);pen=true;}else x.lineTo(X,Y);});
    x.stroke();x.setLineDash([]);
    for(let i=s.arr.length-1;i>=0;i--){if(s.arr[i]!=null){x.fillStyle=s.col;x.beginPath();x.arc(xP(i),yP(s.arr[i]),3.6,0,7);x.fill();break;}}});
  x.fillStyle='#3a4a63';x.font='12px sans-serif';x.textAlign='center';
  [0,Math.floor((N-1)/2),N-1].forEach(i=>{if(i>=0&&i<N)x.fillText('D'+(i+1),xP(i),H-pad.b+16);});
}
function hpMove(e){const p=_hpEl('hpop');const vw=innerWidth,vh=innerHeight,pw=p.offsetWidth||560,ph=p.offsetHeight||210;
  let X=e.clientX+16,Y=e.clientY-ph/2;if(X+pw>vw-8)X=e.clientX-pw-16;if(Y<8)Y=8;if(Y+ph>vh-8)Y=vh-ph-8;
  p.style.left=X+'px';p.style.top=Y+'px';}
function hpHide(){_hpEl('hpop').style.display='none';}
function hpwire(el,key){ el.style.cursor='pointer';
  el.addEventListener('mouseenter',e=>hpShow(key,e,el.querySelector('img')?el.querySelector('img').src:''));
  el.addEventListener('mousemove',hpMove); el.addEventListener('mouseleave',hpHide); }
""".replace('__HTREND__', htrend_json)
