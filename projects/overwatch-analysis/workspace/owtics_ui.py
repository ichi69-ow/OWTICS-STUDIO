# -*- coding: utf-8 -*-
"""
owtics 공통 디자인 시스템 — 모든 HTML 결과물이 공유하는 토큰 + 컴포넌트

왜 필요한가:
  · 지금까지 90여 개 HTML을 만들며 역할군 색(딜러 red만 5종)·헤더·배지가 파일마다 달랐음.
  · 이 모듈 하나를 import 하면 색/폰트/카드/탭/배지/역할군아이콘이 전부 통일됨.

사용법:
  import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  from owtics_ui import BASE_CSS, ROLE, role_icons_js, header, foot, formula_box, grade_of

  HTML = f'''<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1"><title>...</title>
  <style>{BASE_CSS}</style></head><body>
  {header("제목", "부제 HTML", grad="gold")}
  <div class="sec">...</div>
  {foot("owtics.gg · ...")}
  <script>{role_icons_js()} ... </script></body></html>'''

디자인 원칙:
  · 색은 전부 CSS 변수(:root). 한 곳만 바꾸면 전 페이지 반영.
  · 역할군 색은 CLAUDE.md 브랜드값 유지(딜 #e25555 / 탱 #5a8fd4 / 폿 #5ad45a) — 인지 혼란 방지.
  · 어두운 테마 고정. 텍스트는 slate 5단계 스케일로 위계 표현.
  · 아이콘/배지는 영상 실제 에셋(brand_assets.json) 사용 — build_brand_assets.py로 추출.
"""
import os, json

# ── 브랜드 에셋 (영상 실제 파일 base64, build_brand_assets.py 산출) ────────
_BA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'brand_assets.json')
try:
    with open(_BA_PATH, encoding='utf-8') as _f:
        BRAND = json.load(_f)
except Exception:
    BRAND = {}
def brand_asset(key):
    """data URI 반환(없으면 '')."""
    return BRAND.get(key, '')

# ── 역할군 단일 정의 (색·한글명·아이콘) ───────────────────────────────────
# 톤다운(뮤트) — 영웅 아이콘(원색)이 주인공, 역할 구분은 은은한 힌트
ROLE = {
    'DAMAGE':  {'ko': '딜러',   'color': '#c27a7a', 'css': '--dmg'},   # 더스티 로즈
    'TANK':    {'ko': '탱커',   'color': '#7391bd', 'css': '--tank'},  # 스틸 블루
    'SUPPORT': {'ko': '서포터', 'color': '#78b386', 'css': '--supp'},  # 세이지 그린
}
ROLE_KO = {k: v['ko'] for k, v in ROLE.items()}

# SVG 아이콘 (fill은 currentColor → 쓰는 쪽에서 color 로 역할군색 지정)
_ICON = {
    'DAMAGE':  '<svg viewBox="0 0 100 100" fill="currentColor"><rect x="16" y="12" width="17" height="64" rx="3"/><polygon points="24.5,4 15,20 34,20"/><rect x="42" y="30" width="17" height="46" rx="3"/><polygon points="50.5,22 41,38 60,38"/><rect x="68" y="46" width="17" height="30" rx="3"/><polygon points="76.5,38 67,54 86,54"/></svg>',
    'TANK':    '<svg viewBox="0 0 100 100" fill="currentColor"><path d="M50 6 C34 14 22 16 14 16 C14 46 22 76 50 94 C78 76 86 46 86 16 C78 16 66 14 50 6 Z"/><path d="M50 22 C40 28 32 29 26 29 C26 50 32 70 50 82 C68 70 74 50 74 29 C68 29 60 28 50 22 Z" fill="#0c1220"/></svg>',
    'SUPPORT': '<svg viewBox="0 0 100 100" fill="currentColor"><rect x="38" y="10" width="24" height="80" rx="7"/><rect x="10" y="38" width="80" height="24" rx="7"/></svg>',
}

def role_icons_js(var='ROLE_ICONS'):
    """JS 전역에 역할군 아이콘 data URI(실제 에셋) 주입 + ROLE_COLOR/ROLE_KO.
       JS에서 <img src=ROLE_ICONS[role]> 또는 mask 로 사용."""
    body = ','.join(f"'{k}':'{brand_asset(_ROLE_ASSET[k])}'" for k in ROLE)
    cols = ','.join(f"'{k}':'{ROLE[k]['color']}'" for k in ROLE)
    kos  = ','.join(f"'{k}':'{ROLE[k]['ko']}'" for k in ROLE)
    return (f"const {var}={{{body}}};"
            f"const ROLE_COLOR={{{cols}}};"
            f"const ROLE_KO={{{kos}}};")
def brand_assets_js(var='BRAND'):
    """JS 전역에 모든 브랜드 에셋 data URI 주입 (상태 아이콘·깃발 등 JS 렌더용)."""
    import json as _j
    return f"const {var}={_j.dumps(BRAND, ensure_ascii=False)};"

def grade_colors_js():
    """JS 전역에 등급색(GC) + 등급순서(GRADES) 주입 — 전 페이지 공통."""
    gc = ','.join(f"'{g}':'{c}'" for g, _, c in GRADES)
    order = ','.join(f"'{g}'" for g, _, _ in GRADES)
    return f"const GC={{{gc}}};const GRADES=[{order}];"

# ── 메타지수 등급 (마스터+ 6개월 기준, 익숙한 컷) ──────────────────────────
# 브랜드: 빨강(S+)→주황(S)→금(A)→흰(B)→회색(C/D) · "빨강=강함"
GRADES = [('S+', 40, '#e5352b'), ('S', 30, '#f06414'), ('A', 24, '#fbbf24'),
          ('B', 20, '#e2e8f0'), ('C', 15, '#94a3b8'), ('D', 0, '#64748b')]
GRADE_COLOR = {g: c for g, _, c in GRADES}
def grade_of(m):
    for g, th, c in GRADES:
        if m >= th: return g, c
    return 'D', '#64748b'

# ── 영상 에셋 아이콘 헬퍼 ─────────────────────────────────────────────────
_ROLE_ASSET = {'DAMAGE': 'role_damage', 'TANK': 'role_tank', 'SUPPORT': 'role_support'}
def role_icon(role_key, size='1em', color=None):
    """역할군 아이콘(실제 공격/탱커/힐러.png) — 역할색으로 틴트. 에셋 없으면 SVG 폴백."""
    u = brand_asset(_ROLE_ASSET[role_key]); col = color or ROLE[role_key]['color']
    if u:
        return f'<span class="ricon" style="--u:url({u});width:{size};height:{size};color:{col}"></span>'
    return f'<span class="ricon" style="color:{col};width:{size};height:{size}">{_ICON[role_key]}</span>'
def tier_badge(grade, size='30px', color=None):
    """티어레터(실제 s/a/B/C/D.png) — 등급색 틴트. S+는 S레터+빨강+. 에셋 없으면 텍스트."""
    base = grade.replace('+', ''); u = brand_asset('tier_' + base.lower())
    col = color or GRADE_COLOR.get(grade, '#94a3b8')
    plus = f'<sup style="font-size:.55em;font-weight:900;color:{GRADE_COLOR["S+"]};vertical-align:top">+</sup>' if '+' in grade else ''
    if u:
        return (f'<span style="display:inline-flex;align-items:flex-start">'
                f'<span class="tletter" style="--u:url({u});width:{size};height:{size};color:{col}"></span>{plus}</span>')
    return f'<span style="font-weight:900;color:{col}">{grade}</span>'
def status_img(key, size='1em', cls=''):
    """컬러 상태 에셋 원본(상승 up/하락 down/물음표 question/적폐 avoid/비커 beaker/체크 check/깃발 flag_*)."""
    u = brand_asset(key)
    return f'<img class="bimg {cls}" src="{u}" style="width:{size};height:{size}" alt="{key}">' if u else ''
def gear_icon(tag='rework', size='1em'):
    """패치 톱니(실제 에셋) — 필요포인트 체계로 틴트: buff=파랑/nerf=빨강/rework=회색."""
    u = brand_asset('gear'); col = {'buff': '#3b82f6', 'nerf': '#ef4444', 'rework': '#64748b', 'adjust': '#64748b'}.get(tag, '#64748b')
    return f'<span class="gearic" style="--u:url({u});width:{size};height:{size};color:{col}"></span>' if u else ''
def season_icon(kind='cur'):
    """시즌 추이 선 글리프 — hover 그래프 선과 의미 일치.
       cur=이번시즌(빨강 실선+끝점) / prev=지난시즌(회색 점선) / alt=아시아현시즌(파랑 실선)."""
    cfg = {'cur': ('var(--accent2)', '', True), 'prev': ('var(--tx-mut)', 'stroke-dasharray="3 2.4"', False),
           'alt': ('#63b3ed', '', False)}.get(kind, ('var(--accent2)', '', True))
    col, dash, dot = cfg
    end = f'<circle cx="22" cy="3.5" r="2.4" fill="{col}"/>' if dot else ''
    return (f'<svg class="sicon" viewBox="0 0 24 16" fill="none" aria-hidden="true">'
            f'<polyline points="2,12 8,8 14,10 22,3.5" stroke="{col}" stroke-width="2.4" '
            f'stroke-linecap="round" stroke-linejoin="round" {dash}/>{end}</svg>')
def check_icon(color='var(--up)'):
    """심플 체크(✓) — 인라인 SVG."""
    return (f'<svg class="ii" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
            f'<path d="M4 12.5 L10 18.5 L20 6" stroke="{color}" stroke-width="3.2" '
            f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
def dislike_icon(color='var(--accent2)'):
    """싫어서 밴 — 심플 찡그린 얼굴(😤 대체)."""
    return (f'<svg class="ii" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
            f'<circle cx="12" cy="12" r="9.3" stroke="{color}" stroke-width="2"/>'
            f'<circle cx="8.6" cy="10" r="1.3" fill="{color}"/><circle cx="15.4" cy="10" r="1.3" fill="{color}"/>'
            f'<path d="M8 16.2 Q12 13.2 16 16.2" stroke="{color}" stroke-width="2" stroke-linecap="round"/></svg>')
def ban_icon(color='var(--down)'):
    """고밴 — 링+슬래시(안쪽 흰색 없음, 투명). 🚫 대체."""
    return (f'<svg class="ii" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
            f'<circle cx="12" cy="12" r="9.3" stroke="{color}" stroke-width="2.4"/>'
            f'<line x1="5.6" y1="5.6" x2="18.4" y2="18.4" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/></svg>')
# ── 티어 로고 (오리지널 셰브론 엠블럼, OW 랭크 위계 참조) ──────────────────
TIER_LOGO = {  # (색, 셰브론수) — 고=마스터앰버 / 중=다이아블루 / 저=브론즈
    'high': ('#f0a020', 3), 'mid': ('#58b0e8', 2), 'low': ('#c0894f', 1),
}
def tier_logo(tier, size='1.3em'):
    """고/중/저 티어 엠블럼 — 위로 쌓인 셰브론(많을수록 상위)."""
    col, n = TIER_LOGO.get(tier, TIER_LOGO['high'])
    chev = ''.join(
        f'<path d="M7 {34 - i * 9} L20 {34 - i * 9 - 9} L33 {34 - i * 9}" stroke="{col}" '
        f'stroke-width="3.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        for i in range(n))
    return (f'<svg class="tlogo" viewBox="0 0 40 40" style="width:{size};height:{size}" aria-hidden="true">'
            f'{chev}</svg>')
def asia_flag_svg(size='1.6em'):
    """아시아 서버 엠블럼 — 국기 없으므로 지구본(동쪽 붉은 점) 플래그."""
    return (f'<svg class="rflag" viewBox="0 0 72 48" style="width:{size}" aria-hidden="true">'
            f'<rect width="72" height="48" rx="6" fill="#1d4ed8"/>'
            f'<circle cx="36" cy="24" r="14.5" fill="#12277a"/>'
            f'<circle cx="36" cy="24" r="14.5" fill="none" stroke="#dbeafe" stroke-width="1.5"/>'
            f'<ellipse cx="36" cy="24" rx="5.6" ry="14.5" fill="none" stroke="#dbeafe" stroke-width="1.1"/>'
            f'<line x1="21.5" y1="24" x2="50.5" y2="24" stroke="#dbeafe" stroke-width="1.1"/>'
            f'<path d="M23.5 16 Q36 20 48.5 16" stroke="#dbeafe" stroke-width="1" fill="none"/>'
            f'<path d="M23.5 32 Q36 28 48.5 32" stroke="#dbeafe" stroke-width="1" fill="none"/>'
            f'<circle cx="43" cy="18" r="3.3" fill="#ef4444"/></svg>')
def region_flag(key, size='1.6em'):
    """지역 flag: kr/eu/us=실제 깃발 에셋, asia=지구본 엠블럼. 너비만 지정(비율 유지)."""
    if key in ('asia', 'as'):
        return asia_flag_svg(size)
    u = brand_asset('flag_' + key)
    return f'<img class="rflag" src="{u}" style="width:{size}" alt="{key}">' if u else ''

# ── 디자인 토큰 + 기본 컴포넌트 CSS ───────────────────────────────────────
# TOKENS_CSS = 폰트 @import + :root 토큰만 (커스텀 레이아웃 페이지가 가볍게 채택)
TOKENS_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Nanum+Gothic:wght@400;700;800&display=swap');
:root{
  /* 폰트: 나눔고딕 (Light~ExtraBold, 로컬 설치 우선→구글폰트 폴백) */
  --font:'Nanum Gothic','NanumGothic','나눔고딕','NanumBarunGothic','Malgun Gothic',sans-serif;
  /* 표면 */
  --bg:#07090f; --surface:#0c1220; --surface-2:#0f1724; --popup:#0c1525;
  /* 테두리 */
  --border:#1e293b; --border-soft:#0f1929; --border-strong:#334155; --divider:#131f33;
  /* 텍스트 (slate 5단계 위계) */
  --tx:#e2e8f0; --tx2:#cbd5e1; --tx-mut:#94a3b8; --tx-dim:#64748b; --tx-faint:#475569;
  /* 의미색 (상승=초록 / 하락=빨강 — 영상 화살표와 동일) */
  --up:#22c55e; --up-strong:#16a34a; --down:#ef4444; --down-strong:#dc2626;
  --neutral:#64748b; --info:#3b82f6; --new:#a855f7;
  /* 강조 (브랜드: 주황 #f06414 = OW2 로고 / 적폐빨강 #e5352b) */
  --accent:#f06414; --accent2:#e5352b;
  /* 역할군 (톤다운: 영웅 아이콘 원색이 주인공, 역할은 은은한 힌트) */
  --dmg:#c27a7a; --tank:#7391bd; --supp:#78b386;
  /* 등급 (적폐빨강 → 주황 → 금 → 흰 → 회색: 빨강=강함 브랜드) */
  --g-splus:#e5352b; --g-s:#f06414; --g-a:#fbbf24; --g-b:#e2e8f0; --g-c:#94a3b8; --g-d:#64748b;
  /* 패치 플래그 (필요 포인트.txt: 버프=파랑/너프=빨강/리워크=회색/불명=보라/패치예정=주황) */
  --flag-buff:#3b82f6; --flag-nerf:#ef4444; --flag-rework:#64748b; --flag-unknown:#a855f7; --flag-soon:#f06414;
  /* 밀도 — 방송 오버레이식 고밀도. 한 곳에서 전역 여백 조절 */
  --maxw:1480px; --pad-page:8px; --pad-card:9px 12px; --pad-head:11px; --gap:7px; --sec-mb:8px; --radius:11px;
}
"""

BASE_CSS = TOKENS_CSS + """
*{margin:0;padding:0;box-sizing:border-box}
body{background:var(--bg);color:var(--tx);font-family:var(--font);font-weight:400;font-size:16px;max-width:var(--maxw);margin:0 auto;padding:var(--pad-page)}
/* 나눔고딕 weight 스케일 (상황별): light 400 / 기본 400 / 강조 700 / 최강조 800 */
.w-light{font-weight:400}.w-reg{font-weight:400}.w-bold{font-weight:700}.w-xbold{font-weight:800}

/* 헤더 */
.hd{text-align:center;padding:var(--pad-head);background:linear-gradient(135deg,#0c1220,#15161f);border-radius:var(--radius);border:1px solid var(--border);margin-bottom:var(--sec-mb)}
/* 기본 제목 그라데이션 = 브랜드(주황→적폐빨강, 영상 타이틀과 동일) */
.hd h1{font-size:clamp(28px,2.4vw,44px);font-weight:900;margin-bottom:4px;background:linear-gradient(135deg,var(--accent),var(--accent2));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hd.grad-warm h1{background:linear-gradient(135deg,var(--accent),var(--g-a));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hd.grad-gold h1{background:linear-gradient(135deg,#fbbf24,#34d399);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hd.grad-pink h1{background:linear-gradient(135deg,var(--accent2),var(--accent));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hd.grad-blue h1{background:linear-gradient(135deg,#f87171,#60a5fa);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.hd .s{font-size:clamp(13px,1.05vw,17px);color:var(--tx-mut);line-height:1.5}
.hd .s code{background:rgba(255,255,255,.07);padding:1px 7px;border-radius:5px;color:var(--tx2);font-size:.92em}
.hd .warn{color:var(--accent);font-weight:700}

/* 카드 */
.sec{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:var(--pad-card);margin-bottom:var(--sec-mb)}
.sec h3{font-size:clamp(17px,1.5vw,24px);font-weight:800;margin-bottom:4px}
.sec .cap{font-size:clamp(12px,1vw,15px);color:var(--tx-dim);margin-bottom:9px;line-height:1.45}

/* 통합 상단 바(topbar) — 제목+부제 한 박스, 고정 px(확대/와이드에 안 커짐) */
.topbar{background:linear-gradient(135deg,#0c1220,#15161f);border:1px solid var(--border);border-radius:var(--radius);padding:8px 14px;margin-bottom:var(--sec-mb)}
.topbar .tbrow1{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
.topbar .tbt{font-size:23px;font-weight:900;white-space:nowrap;margin:0;background:linear-gradient(135deg,var(--accent),var(--accent2));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.topbar.grad-warm .tbt{background:linear-gradient(135deg,var(--accent),var(--g-a));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.topbar.grad-gold .tbt{background:linear-gradient(135deg,#fbbf24,#34d399);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.topbar.grad-pink .tbt{background:linear-gradient(135deg,var(--accent2),var(--accent));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.topbar.grad-blue .tbt{background:linear-gradient(135deg,#f472b6,#5a8fd4);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.topbar .tbsub{font-size:13px;color:var(--tx-mut);margin-top:4px;line-height:1.35}
.topbar .tbsub .warn{color:var(--accent);font-weight:700}
.topbar .tbsub b{color:var(--tx2)}
.topbar .tbsub code{background:rgba(255,255,255,.07);padding:1px 6px;border-radius:4px;color:var(--tx2);font-size:.92em}

/* 탭 */
.tabs{display:flex;gap:var(--gap);justify-content:center;margin:var(--sec-mb) 0}
.tab{padding:9px 26px;border-radius:9px;border:1px solid var(--border-strong);background:transparent;color:var(--tx-dim);font-size:clamp(16px,1.4vw,22px);font-weight:800;cursor:pointer;font-family:inherit;transition:.15s}
.tab:hover{color:var(--tx2);border-color:#475569}
.tab.on{color:#fff;border-color:transparent}

/* 공식 박스 (전 페이지 상시 노출 원칙) */
.formula{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;justify-content:center;font-size:clamp(13px,1.1vw,17px);color:var(--tx2);background:rgba(251,191,36,.05);border:1px solid #2a2415;border-radius:var(--radius);padding:7px 12px;margin-bottom:var(--sec-mb)}
.formula b{color:var(--accent)}
.formula code{background:rgba(255,255,255,.06);padding:2px 8px;border-radius:5px;color:var(--tx);font-size:.95em}

/* KPI 카드 그리드 */
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:var(--gap);margin-bottom:var(--sec-mb)}
.kpi{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:10px;text-align:center}
.kpi .v{font-size:clamp(30px,3vw,52px);font-weight:900;line-height:1.05}
.kpi .l{font-size:clamp(12px,1vw,15px);color:var(--tx-mut);font-weight:700;margin-top:4px}

/* 역할군/티어/상태 아이콘 — 영상 실제 에셋
   흰색 모노 에셋(역할·티어레터·톱니)은 mask로 색 틴트, 컬러 에셋(화살표·깃발)은 .bimg 원본 */
.ricon,.tletter,.gearic{display:inline-block;background:currentColor;
  -webkit-mask:var(--u) center/contain no-repeat;mask:var(--u) center/contain no-repeat}
.ricon{width:1em;height:1em;vertical-align:-0.14em}
.ricon svg{width:100%;height:100%}
.bimg{display:inline-block;object-fit:contain;vertical-align:middle}
.sicon{width:1.6em;height:1.05em;vertical-align:-0.18em}
.ii{width:1.15em;height:1.15em;vertical-align:-0.22em}
.tlogo{display:inline-block;vertical-align:-0.25em}
.rflag{height:auto;border-radius:5px;vertical-align:middle;box-shadow:0 1px 3px rgba(0,0,0,.4)}
.rhead{font-size:12.5px;font-weight:800;display:inline-flex;align-items:center;justify-content:center;gap:5px}

/* 등락 배지 */
.rc{font-size:11px;font-weight:900;padding:2px 6px;border-radius:5px;color:#fff;line-height:1.25;display:inline-block}
.rc.up{background:var(--up-strong)}.rc.dn{background:var(--down-strong)}.rc.eq{background:var(--neutral)}.rc.in{background:#0891b2}
/* 신규 배지 */
.nb{font-size:10px;font-weight:800;background:var(--new);color:#fff;padding:1px 5px;border-radius:4px;display:inline-block}
/* 밴 배지 */
.bn{font-size:11px;font-weight:900;padding:2px 6px;border-radius:5px;display:inline-block;line-height:1.25}
.bn.hi{background:#7f1d1d;color:#fecaca;border:1px solid #b91c1c}
.bn.rise{background:#7c2d12;color:#fed7aa;border:1px solid #ea580c}
/* 상태 배지(아이콘형) — 영상 에셋/이모지 + 숫자 */
.sbadge{display:inline-flex;align-items:center;gap:5px;font-size:clamp(14px,1.2vw,18px);font-weight:800;padding:3px 9px;border-radius:8px;background:var(--surface-2);border:1px solid var(--border);line-height:1.2}
.sbadge img{width:1.15em;height:1.15em;object-fit:contain;vertical-align:middle}
.sbadge.up{color:var(--up)} .sbadge.dn{color:var(--down)} .sbadge.eq{color:var(--tx-dim)}
.sbadge.new{color:var(--new)} .sbadge.fire{color:#fb923c} .sbadge.angry{color:#f472b6} .sbadge.ban{color:var(--down)}

/* 범례 / 푸터 */
.leg{display:flex;flex-wrap:wrap;gap:8px 18px;justify-content:center;font-size:clamp(12px,1vw,15px);color:var(--tx-mut);margin-top:8px;padding-top:7px;border-top:1px solid var(--divider)}
.leg b{color:var(--tx2)}
.leg i{width:12px;height:12px;border-radius:3px;display:inline-block;vertical-align:-1px;margin-right:3px}
.foot{text-align:center;color:var(--tx-faint);font-size:clamp(11px,.9vw,14px);margin:10px 0 4px;line-height:1.5}

@media(max-width:720px){.kpis{grid-template-columns:1fr}:root{--pad-page:7px}}
"""

# ── 빌더 헬퍼 ─────────────────────────────────────────────────────────────
def header(title, subtitle='', grad='brand'):
    """grad: 'brand'(주황→적폐빨강·기본) / 'warm'(주황→금) / 'gold'(금→초록·레거시) / 'pink' / 'blue'"""
    cls = {'brand': '', 'warm': ' grad-warm', 'gold': ' grad-gold',
           'pink': ' grad-pink', 'blue': ' grad-blue'}.get(grad, '')
    sub = f'<div class="s">{subtitle}</div>' if subtitle else ''
    return f'<div class="hd{cls}"><h1>{title}</h1>{sub}</div>'

def topbar(title, subtitle='', grad='brand', right=''):
    """통합 상단 바 — 제목(+우측 옵션)+부제 한 박스. 고정 px(확대/와이드에 안 커짐).
       grad: brand(주황→적폐빨강) / warm / gold / pink / blue. right=제목줄 우측 인라인 HTML."""
    cls = {'brand': '', 'warm': ' grad-warm', 'gold': ' grad-gold',
           'pink': ' grad-pink', 'blue': ' grad-blue'}.get(grad, '')
    sub = f'<div class="tbsub">{subtitle}</div>' if subtitle else ''
    return f'<div class="topbar{cls}"><div class="tbrow1"><h1 class="tbt">{title}</h1>{right}</div>{sub}</div>'

def foot(text):
    return f'<div class="foot">{text}</div>'

# 등급 컷 라벨 (티어 레터 옆/공식박스 공용)
GRADE_CUT = {'S+': '40↑', 'S': '30↑', 'A': '24↑', 'B': '20↑', 'C': '15↑', 'D': '<15'}
def formula_box(mode='full', cuts=True):
    """메타지수 공식 박스. mode='full'=밴포함, 'trend'=밴제외. cuts=False면 등급컷 생략(티어 레터에 통합한 경우)."""
    cut = '<span>등급 S+40 / S30 / A24 / B20 / C15</span>' if cuts else ''
    if mode == 'trend':
        return ('<div class="formula"><b>메타지수(추세·밴 제외)</b>'
                '<code>(픽 + (승−50)×3) × 0.5 + 17</code>' + cut + '</div>')
    return ('<div class="formula"><b>메타지수</b>'
            '<code>(픽 + (승−50)×3 + 밴×0.3) × 0.5 + 17</code>'
            '<span>🔥 강해서밴 · 😤 싫어서밴</span>' + cut + '</div>')

def role_chip(role_key, size='1.1em'):
    """인라인 역할군 아이콘(실제 에셋)+이름 (서버사이드 렌더용)."""
    r = ROLE[role_key]
    return (f'<span class="rhead" style="color:{r["color"]}">'
            f'{role_icon(role_key, size)}{r["ko"]}</span>')

if __name__ == '__main__':
    # 토큰/컴포넌트 전수 쇼케이스 HTML 생성
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    rc = ''.join(role_chip(k, '1.4em') + '&nbsp;&nbsp;&nbsp;' for k in ROLE)
    grds = ''.join(tier_badge(g, '46px') + '&nbsp;&nbsp;' for g, _, _ in GRADES)
    def _cell(inner, lbl):
        return (f'<span style="display:inline-flex;flex-direction:column;align-items:center;gap:4px;width:64px">'
                f'{inner}<span style="font-size:9.5px;color:var(--tx-mut)">{lbl}</span></span>')
    status_row = ''.join(_cell(status_img(k, '34px'), lbl) for k, lbl in
                         [('up', '상승'), ('down', '하락'), ('question', '불명'), ('avoid', '적폐'), ('beaker', '패치예정'), ('check', '체크')])
    gear_row = ''.join(_cell(f'<span style="font-size:30px">{gear_icon(t, "30px")}</span>', lbl) for t, lbl in
                       [('nerf', '너프'), ('buff', '버프'), ('rework', '리워크')])
    flag_row = ''.join(_cell(region_flag(k, '54px'), lbl) for k, lbl in
                       [('kr', '한국'), ('asia', '아시아'), ('eu', '유럽'), ('us', '북미')])
    tier_row = ''.join(_cell(tier_logo(k, '40px'), lbl) for k, lbl in
                       [('high', '고티어'), ('mid', '중티어'), ('low', '저티어')])
    logo = status_img('logo_ow2', '150px') + '&nbsp;&nbsp;' + status_img('icon_comp', '34px')
    swatches = ''
    for grp, items in [
        ('표면', [('--bg', '배경'), ('--surface', '카드'), ('--surface-2', '카드2'), ('--popup', '팝업')]),
        ('테두리', [('--border', 'border'), ('--border-soft', 'soft'), ('--border-strong', 'strong'), ('--divider', 'divider')]),
        ('텍스트', [('--tx', 'tx'), ('--tx2', 'tx2'), ('--tx-mut', 'mut'), ('--tx-dim', 'dim'), ('--tx-faint', 'faint')]),
        ('의미', [('--up', 'up'), ('--down', 'down'), ('--info', 'info'), ('--new', 'new'), ('--accent', 'accent'), ('--accent2', 'accent2')]),
        ('역할군', [('--dmg', '딜러'), ('--tank', '탱커'), ('--supp', '서포터')]),
    ]:
        cells = ''.join(
            f'<div class="sw"><div class="box" style="background:var({v})"></div>'
            f'<div class="swl">{lbl}<br><code>{v}</code></div></div>'
            for v, lbl in items)
        swatches += f'<div class="swgrp"><div class="swt">{grp}</div><div class="swrow">{cells}</div></div>'

    HTML = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>owtics 디자인 시스템</title>
<style>{BASE_CSS}
.swgrp{{margin-bottom:14px}}.swt{{font-size:12px;font-weight:800;color:var(--tx2);margin-bottom:7px}}
.swrow{{display:flex;flex-wrap:wrap;gap:10px}}
.sw{{display:flex;flex-direction:column;gap:5px;width:96px}}
.sw .box{{height:46px;border-radius:9px;border:1px solid var(--border-strong)}}
.swl{{font-size:10px;color:var(--tx-mut);line-height:1.4}}.swl code{{font-size:9px;color:var(--tx-dim)}}
.gbadge{{font-weight:900;padding:2px 9px;border-radius:6px;font-size:13px}}
.demo{{display:flex;flex-wrap:wrap;gap:10px;align-items:center}}
</style></head><body>
{header("owtics 디자인 시스템", "모든 결과물이 공유하는 토큰 · 컴포넌트 · 역할군 — 이 페이지가 기준입니다", grad="brand")}
{formula_box('full')}
<div class="sec"><h3>🎨 색 토큰</h3><div class="cap">전부 CSS 변수. 한 곳만 바꾸면 전 페이지에 반영됩니다.</div>{swatches}</div>
<div class="sec"><h3>🎭 역할군 (단일 정의)</h3>
<div class="cap">딜 <code>{ROLE['DAMAGE']['color']}</code> · 탱 <code>{ROLE['TANK']['color']}</code> · 폿 <code>{ROLE['SUPPORT']['color']}</code> — 톤다운(영웅 아이콘이 주인공) · 아이콘 색은 currentColor 상속</div>
<div class="demo" style="font-size:18px">{rc}</div></div>
<div class="sec"><h3>🏅 등급 배지 <span style="font-size:11px;color:var(--tx-dim);font-weight:600">· 실제 티어레터 에셋(s/a/B/C/D.png) 등급색 틴트</span></h3><div class="cap">마스터+ 6개월 기준 익숙한 컷 · S+는 S레터+빨강＋</div><div class="demo" style="align-items:flex-end">{grds}</div></div>
<div class="sec"><h3>🎬 영상 브랜드 에셋 <span style="font-size:11px;color:var(--tx-dim);font-weight:600">· D:\\프리셋\\티어표 프리셋 실제 파일</span></h3>
<div class="cap">상태 아이콘(.mov 알파 프레임)·패치 톱니(필요포인트 틴트)·지역 깃발 — 전부 실제 에셋 그대로 도입</div>
<div class="demo" style="gap:14px;margin-bottom:12px">{status_row}</div>
<div class="demo" style="gap:14px;margin-bottom:12px">{gear_row}<span style="color:var(--tx-dim);font-size:10px">← 톱니 색 = 버프파랑/너프빨강/리워크회색</span></div>
<div style="font-size:11px;color:var(--tx-dim);font-weight:700;margin:14px 0 6px;padding-top:12px;border-top:1px solid var(--divider)">지역 flag (아시아=지구본 엠블럼, 나머지=실제 국기)</div>
<div class="demo" style="gap:16px">{flag_row}</div>
<div style="font-size:11px;color:var(--tx-dim);font-weight:700;margin:14px 0 6px">티어 로고 (셰브론 많을수록 상위 · OW 랭크 위계 참조, 오리지널)</div>
<div class="demo" style="gap:16px">{tier_row}</div>
<div class="demo" style="margin-top:14px;padding-top:12px;border-top:1px solid var(--divider)">{logo}</div></div>
<div class="sec"><h3>🔖 상태 배지 <span style="font-size:11px;color:var(--tx-dim);font-weight:600">· 아이콘/이모지형 (영상 에셋 + 숫자)</span></h3>
<div class="cap">순위 등락=실제 상승/하락 원형 에셋 · 밴 성격을 🔥강해서/😤싫어서/🚫고밴 으로 구분</div>
<div class="demo" style="gap:10px">
<span class="sbadge up" title="순위 상승">{status_img('up','1.15em')}3</span>
<span class="sbadge dn" title="순위 하락">{status_img('down','1.15em')}2</span>
<span class="sbadge eq" title="순위 유지">➖</span>
<span class="sbadge new" title="신규 진입">🆕</span>
<span class="sbadge" style="color:var(--up)" title="체크">{check_icon()}47</span>
<span class="sbadge angry" title="싫어서 밴(짜증밴)">{dislike_icon()}32</span>
<span class="sbadge ban" title="고밴">{ban_icon()}15</span></div></div>
<div class="sec"><h3>🧩 탭 / KPI</h3>
<div class="tabs"><button class="tab on" style="background:var(--accent);">고티어</button><button class="tab">중티어</button><button class="tab">저티어</button></div>
<div class="kpis"><div class="kpi"><div class="v" style="color:var(--accent)">69.3</div><div class="l">독트린 메타지수</div></div>
<div class="kpi"><div class="v" style="color:var(--up)">+6.0</div><div class="l">시즌 전환 변동폭</div></div>
<div class="kpi"><div class="v" style="color:var(--info)">54</div><div class="l">영웅 수</div></div></div></div>
<div class="sec"><h3>📊 범례 <span style="font-size:11px;color:var(--tx-dim);font-weight:600">· 역할군=실제 에셋 · 시즌=추이 선 글리프</span></h3><div class="leg">
<span>{role_icon('DAMAGE','1.2em')}<b>딜러</b></span><span>{role_icon('TANK','1.2em')}<b>탱커</b></span>
<span>{role_icon('SUPPORT','1.2em')}<b>서포터</b></span>
<span>{season_icon('cur')}<b>이번 시즌</b></span><span>{season_icon('prev')}지난 시즌</span>
<span>{season_icon('alt')}아시아 현시즌</span></div></div>
{foot("owtics.gg · 디자인 시스템 v2 (영상 에셋 도입) · owtics_ui.py + brand_assets.json")}
</body></html>"""
    from pathlib import Path
    Path('workspace/design_system.html').write_text(HTML, encoding='utf-8')
    print("OK 역할군:", {k: ROLE[k]['color'] for k in ROLE})
    print("OK 등급:", [g for g, _, _ in GRADES])
    print("✅ 저장: workspace/design_system.html")
