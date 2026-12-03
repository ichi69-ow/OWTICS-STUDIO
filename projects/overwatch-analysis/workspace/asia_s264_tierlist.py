"""
S26:4 아시아 티어리스트 (스냅샷) — 2026-06-17~ (1주치, 초기)
  · 메타 = (픽 + (승−50)×3 + 밴×0.3) × 0.5 + 17 · 등급 S+40/S30/A24/B20/C15
  · 티어: 고(마+그마) / 중(플·에메·다이 — Emerald 신설 반영) / 저(브실골)
서버: 아시아 · PC · 경쟁전 · gm1+2
"""
import os, sys, json, base64, datetime
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hero_popup import POPUP_CSS, POPUP_HTML, popup_js, collect_trend, collect_seasons
from patch_notes import patchnotes_js
from owtics_ui import BASE_CSS, ROLE, ROLE_KO, grade_colors_js, header, formula_box, foot, role_icons_js, brand_assets_js, tier_logo, GRADE_CUT
# AWS 자격증명 있으면 라이브 쿼리, 없으면 캐시 폴백 (UI 리스킨은 데이터 재조회 불필요)
USE_AWS = all(os.environ.get(k) for k in ('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY'))
CACHE = Path('workspace/.cache/asia_s264_tierlist.json')
if USE_AWS:
    import deltalake, duckdb
    so={'AWS_REGION':'ap-northeast-1','AWS_ACCESS_KEY_ID':os.environ['AWS_ACCESS_KEY_ID'],'AWS_SECRET_ACCESS_KEY':os.environ['AWS_SECRET_ACCESS_KEY'],'AWS_SESSION_TOKEN':os.environ['AWS_SESSION_TOKEN'],'AWS_REQUEST_PAYER':'true'}
    dt=deltalake.DeltaTable('s3://owtics-private/hero-rates-global/transformed',storage_options=so)
    conn=duckdb.connect(':memory:');conn.register('hero_rates_global',dt.to_pyarrow_table())
START='2026-08-12'   # RoT S5 시작
TIERS={'high':("'Master','Grandmaster'",'고티어','#fbbf24'),'mid':("'Platinum','Emerald','Diamond'",'중티어','#60a5fa'),'low':("'Bronze','Silver','Gold'",'저티어','#34d399')}
NEW={'디몬'}
hero_ko={'Ana':'아나','Kiriko':'키리코','Tracer':'트레이서','Cassidy':'캐서디','Wuyang':'우양','Emre':'엠레','Illari':'일리아리','Winston':'윈스턴','Sojourn':'소전','Mizuki':'미즈키','D.Va':'디바','Sigma':'시그마','Genji':'겐지','Widowmaker':'위도우메이커','Soldier: 76':'솔저','Hanzo':'한조','Ashe':'애쉬','Sombra':'솜브라','Echo':'에코','Venture':'벤처','Reaper':'리퍼','Reinhardt':'라인하르트','Doomfist':'둠피스트','Mei':'메이','Torbjörn':'토르비욘','Symmetra':'시메트라','Pharah':'파라','Junkrat':'정크랫','Bastion':'바스티온','Moira':'모이라','Lúcio':'루시우','Mercy':'메르시','Baptiste':'바티스트','Zenyatta':'젠야타','Brigitte':'브리기테','Lifeweaver':'라이프위버','Juno':'주노','Junker Queen':'정커퀸','Zarya':'자리야','Roadhog':'로드호그','Orisa':'오리사','Ramattra':'라마트라','Wrecking Ball':'레킹볼','Mauga':'마우가','Hazard':'해저드','Vendetta':'벤데타','Domina':'도미나','Anran':'안란','Jetpack Cat':'제트팩 캣','Sierra':'시에라','Freja':'프레야','Shion':'시온','D.Mon':'디몬','Doctrine':'독트린'}
hero_icon_files={'Ana':'아나.png','Kiriko':'키리코.png','Cassidy':'캐서디.png','Ashe':'애쉬.png','Sigma':'시그마.png','Wuyang':'우양.webp','Genji':'겐지.png','Soldier: 76':'솔저.png','Illari':'일리아리.png','Zenyatta':'젠야타.png','Sojourn':'소전.png','Moira':'모이라.png','Bastion':'바스티온.png','Reaper':'리퍼.png','Winston':'윈스턴.png','Zarya':'자리야.png','Hanzo':'한조.png','Mercy':'메르시.png','Juno':'주노.png','Orisa':'오리사.png','Baptiste':'바티스트.png','Reinhardt':'라인하르트.png','D.Va':'디바.png','Doomfist':'둠피스트.png','Mei':'메이.png','Symmetra':'시메트라.png','Tracer':'트레이서.png','Pharah':'파라.png','Venture':'벤처.png','Vendetta':'벤데타.webp','Echo':'에코.png','Junkrat':'정크랫.png','Lúcio':'루시우.png','Ramattra':'라마트라.png','Junker Queen':'정커퀸.png','Widowmaker':'위도우메이커.png','Sombra':'솜브라.png','Wrecking Ball':'레킹볼.webp','Brigitte':'브리기테.png','Torbjörn':'토르비욘.png','Hazard':'해저드.webp','Roadhog':'로드호그.png','Lifeweaver':'라이프위버.webp','Mauga':'마우가.png','Emre':'엠레.png','Anran':'안란.png','Mizuki':'미즈키.png','Jetpack Cat':'제트팩 캣.png','Domina':'도미나.png','Sierra':'시에라.webp','Freja':'프레야.webp','Shion':'시온.webp','D.Mon':'디몬.webp','Doctrine':'독트린.webp'}
role_ko=ROLE_KO; role_col={k:ROLE[k]['color'] for k in ROLE}  # 공통 디자인시스템(owtics_ui) 단일 정의
def meta(p,w,b): return round((p+(w-50)*3+b*0.3)*0.5+17,1)
def grade(m):
    for c,g in [(40,'S+'),(30,'S'),(24,'A'),(20,'B'),(15,'C'),(-999,'D')]:
        if m>=c: return g
def load_icon(en,size=160):
    fn=hero_icon_files.get(en)
    if not fn: return ''
    p=Path(f'docs/hero/{fn}')
    if not p.exists(): return ''
    try:
        from PIL import Image; import io
        img=Image.open(p).convert('RGBA'); img.thumbnail((size,size),Image.LANCZOS)
        buf=io.BytesIO(); img.save(buf,format='PNG',optimize=True)
        return 'data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()
    except ImportError:
        return 'data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()
if USE_AWS:
    latest=str(conn.execute("SELECT MAX(crawled_at::DATE) FROM hero_rates_global WHERE region='Asia' AND game_mode IN ('1','2')").fetchone()[0])
    data={}
    for tk,(tsql,tlabel,_) in TIERS.items():
        rows=conn.execute(f"""SELECT hero_name, hero_role, AVG(pick_rate) p, AVG(win_rate) w, COALESCE(AVG(ban_rate),0) b
          FROM hero_rates_global WHERE input='PC' AND region='Asia' AND game_mode IN ('1','2') AND tier IN ({tsql})
           AND crawled_at::DATE>='{START}' GROUP BY hero_name, hero_role""").fetchall()
        lst=[]
        for n,role,p,w,b in rows:
            if p is None or w is None: continue
            ko=hero_ko.get(n,n);m=meta(p,w,b)
            lst.append({'ko':ko,'role':role,'icon':load_icon(n),'m':m,'g':grade(m),'p':round(p,1),'w':round(w,1),'b':round(b,1),'new':ko in NEW})
        lst.sort(key=lambda x:x['m'],reverse=True)
        data[tk]=lst
        print(f"  {tlabel}: {len(lst)}명 · 1위 {lst[0]['ko']}({lst[0]['m']}{lst[0]['g']})")

    # === 전시즌(S26:4) 대비 순위/점수 변동 ===
    PREV_START='2026-06-17'   # S26:4
    _cs=datetime.date.fromisoformat(START); _L=datetime.date.fromisoformat(latest)
    _N=(_L-_cs).days+1                                   # 이번 시즌 경과일
    _pend=str(datetime.date.fromisoformat(PREV_START)+datetime.timedelta(days=_N-1))
    for tk,(tsql,tlabel,_) in TIERS.items():
        prows=conn.execute(f"""SELECT hero_name, AVG(pick_rate) p, AVG(win_rate) w, COALESCE(AVG(ban_rate),0) b
          FROM hero_rates_global WHERE input='PC' AND region='Asia' AND game_mode IN ('1','2') AND tier IN ({tsql})
           AND crawled_at::DATE>='{PREV_START}' AND crawled_at::DATE<='{_pend}' GROUP BY hero_name""").fetchall()
        pmeta={}; pban={}
        for n,p,w,b in prows:
            if p is None or w is None: continue
            ko=hero_ko.get(n,n); pmeta[ko]=meta(p,w,b); pban[ko]=round(b,1)
        plist=sorted(pmeta.items(),key=lambda x:x[1],reverse=True)
        prank={ko:i+1 for i,(ko,mm) in enumerate(plist)}
        for i,h in enumerate(data[tk]):
            pmv=pmeta.get(h['ko'])
            h['pm']=pmv
            h['dm']=round(h['m']-pmv,1) if pmv is not None else None      # 점수변동
            h['rc']=(prank[h['ko']]-(i+1)) if h['ko'] in prank else None  # 순위변동(+면 상승)
            h['pb']=pban.get(h['ko'])                                     # 전시즌 밴율
            h['db']=round(h['b']-h['pb'],1) if h['ko'] in pban else None  # 밴율 변동
    payload={'data':data,'tiers':{k:{'label':v[1],'color':v[2]} for k,v in TIERS.items()},'roleKo':role_ko,'roleCol':role_col,'range':f'{START}~{latest}','prevRange':f'{PREV_START}~{_pend}'}
    # 상세추이 팝업 (티어별 일별)
    HTREND={tk: collect_seasons(conn,'Asia',v[0],cur_start='2026-08-12',prev_start='2026-06-17',key_map=lambda en:hero_ko.get(en,en)) for tk,v in TIERS.items()}
    CACHE.parent.mkdir(parents=True,exist_ok=True)
    CACHE.write_text(json.dumps({'payload':payload,'htrend':HTREND},ensure_ascii=False),encoding='utf-8')
    print(f"  💾 캐시 저장: {CACHE}")
else:
    print("  ⚠️ AWS 자격증명 없음 → 캐시에서 데이터 로드 (UI 리스킨 모드)")
    _c=json.loads(CACHE.read_text(encoding='utf-8'))
    payload=_c['payload']; HTREND=_c['htrend']
    # 역할군 색/이름은 캐시보다 현재 디자인시스템(owtics_ui) 값을 우선
    payload['roleCol']={k:ROLE[k]['color'] for k in ROLE}; payload['roleKo']=role_ko
    # 아이콘은 로컬 파일에서 고해상도로 재부착 (캐시엔 저해상도라 확대 시 깨짐)
    _ko2en={v:k for k,v in hero_ko.items()}
    for tk in payload['data']:
        for h in payload['data'][tk]:
            en=_ko2en.get(h['ko'])
            if en:
                ic=load_icon(en)
                if ic: h['icon']=ic
        print(f"  {payload['tiers'][tk]['label']}: {len(payload['data'][tk])}명 (캐시·아이콘 재부착)")
for _tk in payload['tiers']: payload['tiers'][_tk]['logo']=tier_logo(_tk,'1.35em')  # 탭용 티어 로고(셰브론)
J=json.dumps(payload,ensure_ascii=False)
htrend_json=json.dumps(HTREND,ensure_ascii=False)
HTML=r"""<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>S26:4 아시아 티어리스트</title><style>
__BASE_CSS__
/* ── 티어리스트 전용 (공통은 owtics_ui BASE_CSS) ── */
body{max-width:none;padding:4px 16px}            /* 16:9 전체 폭 사용, 좌우 여백 최소 */
/* ── 상단 통합 바(topbar) — 한 박스 2줄, 고정 px(확대/와이드에 안 커짐) ── */
.topbar{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:6px 12px;margin-bottom:6px}
.tbrow{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap}
.tbrow1{justify-content:space-between;padding-bottom:5px;margin-bottom:5px;border-bottom:1px solid var(--divider)}
.tbt{font-size:20px;font-weight:900;white-space:nowrap;background:linear-gradient(135deg,var(--accent),var(--accent2));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.tbf{font-size:12.5px;color:var(--tx2)}.tbf b{color:var(--accent)}
.tbsub{font-size:12px;color:var(--tx-mut)}.tbsub .warn{color:var(--accent);font-weight:700}
.topbar .tabs{margin:0;gap:6px}
.topbar .tab{padding:4px 16px;font-size:14px}
.topbar .tlleg{margin:0;padding:0;border:none;gap:6px 14px;font-size:12px}
.tlsec{padding:4px 10px}
/* 역할군 열 = 영웅 수 비례(동일 폭 X → 여백 최소) */
.thead,.trow{display:grid;grid-template-columns:var(--gtc,54px 1fr 1fr 1fr);gap:4px;align-items:stretch}
.thead{border-bottom:2px solid var(--border);padding-bottom:5px;margin-bottom:3px}
.thead .rh{font-size:clamp(17px,1.6vw,24px);font-weight:800;text-align:center;display:flex;align-items:center;justify-content:center;gap:7px}
.rh .ricon{flex-shrink:0}
.trow{padding:2px 0;border-bottom:1px solid var(--border-soft)}.trow:last-child{border-bottom:none}
/* 티어 레터 = 브랜드 그래픽(s/a/B/C/D) + 등급컷 */
.gb{display:flex;flex-direction:column;align-items:center;gap:1px;padding-top:4px}
.gb .tletwrap{display:inline-flex;align-items:flex-start;line-height:1}
.gb .tlet{width:clamp(46px,4.5vw,64px);height:clamp(46px,4.5vw,64px);display:inline-block;background:currentColor;-webkit-mask:var(--u) center/contain no-repeat;mask:var(--u) center/contain no-repeat}
.gb .plus{font-size:clamp(20px,2vw,30px);font-weight:900}
.gb .gcut{font-size:clamp(11px,1vw,14px);font-weight:800;color:var(--tx-dim)}
.rcol{display:flex;flex-wrap:wrap;gap:5px 6px;align-content:flex-start;min-height:10px;border-left:1px solid var(--divider);padding:2px 0 2px 6px}
/* 영웅 칩 — 아이콘 최대, 점수 아이콘 안에 오버레이, 배지 2배 */
.chip{position:relative;width:var(--chipw,clamp(66px,6.1vw,96px));text-align:center}
.chip .ic{position:relative;width:100%}
.chip .ic img,.chip .ic .noimg{width:100%;aspect-ratio:1;border-radius:14px;border:3px solid;object-fit:cover;display:block}
.chip .ic .noimg{display:flex;align-items:center;justify-content:center;font-size:13px;color:var(--tx-mut)}
.chip .cm{position:absolute;left:0;right:0;bottom:0;font-size:clamp(17px,1.75vw,26px);font-weight:900;line-height:1;padding:3px 0 4px;background:linear-gradient(transparent,rgba(4,7,14,.86) 42%);border-radius:0 0 11px 11px;text-shadow:0 1px 5px #000}
.chip .nb{position:absolute;top:-8px;left:-6px;z-index:3;font-size:12px;font-weight:900;padding:1px 7px}
.chip .rc{position:absolute;top:-9px;right:-8px;z-index:3;display:inline-flex;align-items:center;gap:1px;background:rgba(6,9,16,.95);border:1.5px solid var(--border-strong);color:#fff;font-size:15px;font-weight:900;line-height:1;padding:2px 8px 2px 5px;border-radius:999px}
.chip .rc img{width:21px;height:21px;object-fit:contain;border:none;border-radius:0}
.chip .rc.nw{background:var(--new);padding:3px 10px;color:#fff;font-size:15px}
.chip .rc.eq{background:var(--neutral);padding:3px 12px}
.chip .bn{display:inline-flex;align-items:center;gap:2px;margin-top:2px;background:rgba(6,9,16,.92);border:1px solid #7f1d1d;color:#f87171;font-size:13px;font-weight:900;line-height:1;padding:1px 7px 1px 5px;border-radius:999px}
.chip .bn .bi{width:14px;height:14px}
.tlleg{display:flex;flex-wrap:wrap;gap:6px 16px;justify-content:center;align-items:center;font-size:clamp(12px,1vw,15px);color:var(--tx-mut);margin:2px 0 5px;padding-bottom:5px;border-bottom:1px solid var(--divider)}
.tlleg span{display:inline-flex;align-items:center;gap:3px}
.tlleg b{color:var(--tx2)}.mut{color:var(--tx-dim);font-size:.82em}
/* 범례 배지(작게 고정) */
.tlleg .rc{display:inline-flex;align-items:center;gap:2px;background:rgba(6,9,16,.9);border:1px solid var(--border-strong);color:#fff;font-size:12px;font-weight:900;line-height:1;padding:1px 6px 1px 3px;border-radius:999px}
.tlleg .rc img{width:16px;height:16px;object-fit:contain}
.tlleg .rc.nw{background:var(--new);padding:1px 6px}
.tlleg .bn{display:inline-flex;align-items:center;gap:2px;background:rgba(6,9,16,.9);border:1px solid #7f1d1d;color:#f87171;font-size:12px;font-weight:900;line-height:1;padding:1px 6px 1px 4px;border-radius:999px}
.tlleg .bn .bi{width:13px;height:13px}
__POPUP_CSS__
</style></head><body>
<div class="topbar">
  <div class="tbrow tbrow1">
    <h1 class="tbt">🌋 S26:4 아시아 티어리스트</h1>
    <div class="tabs" id="tabs"></div>
    <span class="tbf">메타 <b>(픽+(승−50)×3+밴×0.3)×0.5+17</b> · 🔥강해서밴 😤싫어서밴</span>
  </div>
  <div class="tbrow tbrow2">
    <span class="tbsub">__SUB__</span>
    <div class="tlleg" id="tllegtop"></div>
  </div>
</div>
<div class="sec tlsec"><div id="tl"></div></div>
<div class="foot">owtics.gg · 아시아 · 시즌 초반이라 데이터 더 쌓이면 갱신 권장 · 영웅에 마우스 올리면 상세 추이</div>
__POPUP_HTML__
<script>
__POPUP_JS__
const D=__JSON__;let T='high';
__GRADE_JS__
__ICONS_JS__
const CUT=__CUT__;
const BAN_SVG='<svg class="bi" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9.3" stroke="currentColor" stroke-width="2.8"/><line x1="5.6" y1="5.6" x2="18.4" y2="18.4" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/></svg>';
const ROLES=['TANK','DAMAGE','SUPPORT'];
function tierLet(g){const base=g.replace('+','').toLowerCase();const u=BRAND['tier_'+base];
  const plus=g.includes('+')?`<span class="plus" style="color:${GC[g]}">+</span>`:'';
  return `<div class="gb"><div class="tletwrap"><span class="tlet" style="--u:url(${u});color:${GC[g]}"></span>${plus}</div><div class="gcut">${CUT[g]||''}</div></div>`;}
function chipHTML(x,g){
  const nb=x.new?'<span class="nb">NEW</span>':'';
  let rc='';
  if(!x.new){
    if(x.rc==null) rc='<span class="rc nw">NEW</span>';
    else if(x.rc>0) rc=`<span class="rc up"><img src="${BRAND.up}">${x.rc}</span>`;
    else if(x.rc<0) rc=`<span class="rc dn"><img src="${BRAND.down}">${-x.rc}</span>`;
    else rc='<span class="rc eq">–</span>';
  }
  const img=x.icon?`<img src="${x.icon}" style="border-color:${D.roleCol[x.role]}">`
                  :`<div class="noimg" style="border-color:${D.roleCol[x.role]}">${x.ko}</div>`;
  // 밴 배지: 고밴(≥15%)=🔥강해서/😤싫어서 구분, 또는 전시즌比 급등
  let bn='';const hi=x.b>=15,rise=(x.db!=null&&x.db>=8);
  if(hi||rise){const strong=x.w>=50;bn=`<div class="bn ${hi?'hi':'rise'}">${BAN_SVG}${Math.round(x.b)}</div>`;}
  const cm=`<div class="cm" style="color:${GC[g]}">${x.m}</div>`;   // 아이콘 안에 점수 오버레이
  return `<div class="chip" data-k="${x.ko}"><div class="ic">${nb}${rc}${img}${cm}</div>${bn}</div>`;
}
function roleHead(r){return `<div class="rh" style="color:${D.roleCol[r]}"><span class="ricon" style="--u:url(${ROLE_ICONS[r]});width:1.5em;height:1.5em"></span>${D.roleKo[r]}</div>`;}
function renderTL(){const lst=D.data[T];
  // 역할군 열폭 = 영웅 수 비례(동일 폭 아님 → 딜러 넓게/탱커 좁게, 여백 최소)
  const cnt={TANK:0,DAMAGE:0,SUPPORT:0}; lst.forEach(x=>cnt[x.role]++);
  const gtc=`54px ${Math.max(1,cnt.TANK)}fr ${Math.max(1,cnt.DAMAGE)}fr ${Math.max(1,cnt.SUPPORT)}fr`;
  let h='<div class="thead"><div></div>'+ROLES.map(roleHead).join('')+'</div>';
  GRADES.forEach(g=>{const inG=lst.filter(x=>x.g===g);if(!inG.length)return;
    h+=`<div class="trow">${tierLet(g)}`;
    ROLES.forEach(r=>{h+=`<div class="rcol">${inG.filter(x=>x.role===r).map(x=>chipHTML(x,g)).join('')}</div>`;});
    h+='</div>';});
  const el=document.getElementById('tl'); el.innerHTML=h; el.style.setProperty('--gtc',gtc); fit();}
function fit(){const el=document.getElementById('tl');let w=96;el.style.setProperty('--chipw',w+'px');
  let g=0;while(document.documentElement.scrollHeight>window.innerHeight+1 && w>46 && g++<34){w-=3;el.style.setProperty('--chipw',w+'px');}}
const LEGEND=`<b>전시즌 대비</b><span><span class="rc up" style="position:static"><img src="${BRAND.up}">n</span> 순위↑</span><span><span class="rc dn" style="position:static"><img src="${BRAND.down}">n</span> 순위↓</span><span><span class="rc nw" style="position:static">NEW</span> 신규</span><span><span class="bn hi" style="position:static">${BAN_SVG}n</span> 고밴(≥15%)</span><span style="color:var(--tx-dim)">아이콘 숫자=메타점수 · 마우스오버=상세추이</span>`;
document.getElementById('tllegtop').innerHTML=LEGEND;
document.getElementById('tabs').innerHTML=Object.entries(D.tiers).map(([tk,t])=>`<button class="tab${tk==='high'?' on':''}" data-t="${tk}" style="--c:${t.color}">${t.logo||''} ${t.label}</button>`).join('');
function sel(){document.querySelectorAll('.tab').forEach(b=>{const on=b.dataset.t===T;b.classList.toggle('on',on);b.style.background=on?b.style.getPropertyValue('--c'):'transparent';b.style.borderColor=on?b.style.getPropertyValue('--c'):'#334155';});}
function wireAll(){window.HPOP_TIER=T;
  document.querySelectorAll('#tl .chip[data-k]').forEach(el=>hpwire(el,el.dataset.k));}
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>{T=b.dataset.t;sel();renderTL();wireAll();});
let _rz;window.addEventListener('resize',()=>{clearTimeout(_rz);_rz=setTimeout(()=>renderTL(),150);});
sel();renderTL();wireAll();
</script></body></html>"""
_sub=(f'<span class="warn">⚠️ 시즌 초반 1주치(변동 가능)</span> · Emerald 티어 신설 · 신캐 <b>디몬</b>(탱커) · 중티어=플에메다 · {payload["range"]} · 아시아 PC 경쟁전')
HTML=(HTML.replace('__BASE_CSS__',BASE_CSS).replace('__POPUP_CSS__',POPUP_CSS)
         .replace('__SUB__',_sub)
         .replace('__POPUP_HTML__',POPUP_HTML).replace('__GRADE_JS__',grade_colors_js())
         .replace('__ICONS_JS__',role_icons_js()+brand_assets_js())
         .replace('__CUT__',json.dumps(GRADE_CUT,ensure_ascii=False))
         .replace('__POPUP_JS__',popup_js(htrend_json, patchnotes_js())))
Path('workspace/asia_s264_tierlist.html').write_text(HTML.replace('__JSON__',J),encoding='utf-8')
print("✅ 저장: workspace/asia_s264_tierlist.html")
