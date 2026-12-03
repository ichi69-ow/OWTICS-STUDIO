import json
import os
import random
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse, urljoin, quote

from PIL import Image
from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
from . import store as S
from .media import Cancelled, FF, run, safe_name
from . import comments as CMT


class Blocked(Exception):
    pass


def pages(spec):
    out=set()
    for token in str(spec).replace(' ','').split(','):
        if not token:continue
        match=re.fullmatch(r'(\d+)(?:-(\d+))?',token)
        if not match:raise ValueError('페이지는 1 또는 1-3,5처럼 입력하세요.')
        a=int(match[1]);b=int(match[2] or a)
        if a<1 or b<a or b-a>=10000:raise ValueError('페이지 범위를 확인하세요. 한 번에 10,000페이지까지 가능합니다.')
        out.update(range(a,b+1))
    if not out or len(out)>10000:raise ValueError('페이지를 입력하세요. 한 번에 10,000페이지까지 가능합니다.')
    return sorted(out)


def validate(url):
    p=urlparse(url)
    if p.scheme!='https' or p.hostname!='gall.dcinside.com' or p.username or p.password:
        raise ValueError('https://gall.dcinside.com/ 으로 시작하는 게시판 주소를 입력하세요.')
    if not parse_qs(p.query).get('id'):raise ValueError('게시판 id가 있는 목록 주소가 필요합니다.')
    return p


def chrome_path():
    for base in [os.environ.get('PROGRAMFILES',''),os.environ.get('PROGRAMFILES(X86)',''),os.environ.get('LOCALAPPDATA','')]:
        p=Path(base)/'Google/Chrome/Application/chrome.exe'
        if p.is_file():return str(p)
    return None


class Browser:
    def __enter__(self):
        self.pw=sync_playwright().start()
        try:
            self.browser=self.pw.chromium.launch(executable_path=chrome_path(),headless=True)
            self.context=self.browser.new_context(viewport={'width':1280,'height':1000},locale='ko-KR',bypass_csp=True)
            self.page=self.context.new_page();self.page.set_default_navigation_timeout(35000)
            return self.page
        except Exception:
            self.pw.stop();raise

    def __exit__(self,*args):
        self.browser.close();self.pw.stop()


def guard(page,response):
    if response and response.status in (403,429):raise Blocked(f'사이트 접근 제한(HTTP {response.status}). 작업을 멈췄습니다.')
    text=page.locator('body').inner_text()[:4000]
    if any(x in text for x in ['비정상적인 접근','접근이 제한','자동입력 방지문자','비정상 접근']):
        raise Blocked('사이트에서 접근 확인을 요청했습니다. 브라우저로 확인 후 나중에 이어하세요.')


def collect(url,spec,stop,progress=None,on_page=None,skip_pages=None,on_start=None):
    parsed=validate(url);out={}
    skip_pages=set(skip_pages or [])
    with Browser() as page:
        for num in pages(spec):
            if num in skip_pages:continue
            if stop.is_set():raise Cancelled()
            if on_start:on_start(num)
            query=parse_qs(parsed.query);query['page']=[str(num)]
            target=urlunparse(parsed._replace(query=urlencode(query,doseq=True)))
            response=page.goto(target,wait_until='domcontentloaded');guard(page,response)
            page.wait_for_selector('tr.ub-content',timeout=12000)
            data=page.evaluate('''() => [...document.querySelectorAll('tr.ub-content')].map(r=>({
              no:r.dataset.no||'',type:r.dataset.type||'',
              title:r.querySelector('.gall_tit a')?.innerText.trim()||'',
              rec:r.querySelector('.gall_recommend')?.innerText.trim()||'0',
              replies:r.querySelector('.reply_num')?.innerText||''}))''')
            page_posts=[]
            for post in data:
                if not post['no'].isdigit() or 'notice' in post['type']:continue
                if 'exception_mode=recommend' in url and not post['type'].startswith('icon_recom'):continue
                post.update(list_url=url,url=urlunparse(parsed._replace(path=parsed.path.replace('/lists','/view'),
                        query=urlencode({'id':query['id'][0],'no':post['no']}))),page=num)
                page_posts.append(post)
                if on_page is None:out[post['no']]=post
            if on_page:on_page(num,page_posts)
            if progress:progress(f'{num}페이지 저장 · 이 페이지 {len(page_posts)}개')
            if stop.wait(random.uniform(2,4)):raise Cancelled()
    result=list(out.values())
    if on_page is None:S.atomic_json(S.DATA/'candidates.json',result)
    return result


def split(path):
    with Image.open(path) as im:
        if im.height<=im.width*1.5:return [path.name]
        out=[];step=int(im.width*1.5)
        for i,top in enumerate(range(0,im.height,step),1):
            part=path.with_name(f'{path.stem}_{i:02}.png')
            im.crop((0,top,im.width,min(im.height,top+step))).save(part);out.append(part.name)
        return out


def ext(data,ctype):
    if data[:3]==b'GIF':return '.gif'
    if data[:8]==b'\x89PNG\r\n\x1a\n':return '.png'
    if data[:2]==b'\xff\xd8':return '.jpg'
    if data[:4]==b'RIFF' and data[8:12]==b'WEBP':return '.webp'
    if data[4:8]==b'ftyp':return '.mp4'
    for s in ['webm','mp4','png','webp','jpeg','gif']:
        if s in ctype:return '.jpg' if s=='jpeg' else '.'+s
    raise ValueError('지원하지 않는 미디어 형식입니다.')


def comment_texts(page):
    return page.evaluate('''() => [...document.querySelectorAll('.cmt_list > li')]
      .filter(li=>!li.querySelector('.dory'))
      .map(li=>li.querySelector('.usertxt')?.innerText.trim()||'').filter(Boolean)''')


def snapshot_comments(page,out_dir,meta):
    """Photograph the actual source rows, retaining real styling and metadata.

    Text is enlarged and allowed to wrap for Shorts readability. Nicknames stay
    blurred, reply threads are excluded, and no synthetic timestamps are added.
    """
    chosen=CMT.select(meta,2)
    if len(chosen)<2:return []
    page.add_style_tag(content='''
      .shorts-original-comment{display:grid!important;grid-template-columns:170px minmax(0,1fr) 156px!important;
        width:1080px!important;max-width:none!important;box-sizing:border-box!important;gap:12px!important;
        padding:24px 14px!important;height:auto!important;min-height:130px!important;
        background:#fff!important;border-bottom:1px solid #e7e7e7!important;align-items:start!important;}
      .shorts-original-comment>.addbox{display:contents!important}
      .shorts-original-comment::before,.shorts-original-comment::after{display:none!important}
      .shorts-original-comment .cmt_nickbox{grid-column:1!important;grid-row:1!important;width:170px!important;margin:0!important;
        filter:blur(10px)!important;font-size:20px!important;overflow:hidden!important;}
      .shorts-original-comment .nickname{font-size:20px!important}
      .shorts-original-comment .cmt_txtbox{grid-column:2!important;grid-row:1!important;min-width:0!important;width:auto!important;
        height:auto!important;max-width:none!important;margin:0!important;padding:0!important;float:none!important;}
      .shorts-original-comment .usertxt{font-size:36px!important;font-weight:400!important;line-height:1.55!important;
        width:auto!important;max-width:none!important;white-space:pre-wrap!important;overflow-wrap:anywhere!important;float:none!important;}
      .shorts-original-comment>.fr{grid-column:3!important;grid-row:1!important;width:156px!important;float:none!important;
        font-size:20px!important;line-height:1.5!important;text-align:right!important;color:#999!important;}
      .shorts-original-comment .date_time{font-size:20px!important;color:#999!important;white-space:normal!important;}
    ''')
    folder=out_dir/'comment_rows';folder.mkdir(parents=True,exist_ok=True)
    assets=[];rows=page.locator('.cmt_list > li')
    for target in chosen:
        for i in range(rows.count()):
            row=rows.nth(i);text=row.locator('.usertxt').first
            if not text.count() or row.locator('.dory').count():continue
            if CMT.clean(text.inner_text())!=CMT.clean(target['raw']):continue
            info=row.locator(':scope > .cmt_info').first
            if not info.count():info=row.locator('.cmt_info').first
            if not info.count():continue
            import hashlib
            name=hashlib.sha256(target['raw'].encode()).hexdigest()[:16]+'.png'
            try:
                info.evaluate("e=>e.classList.add('shorts-original-comment')")
                applied=info.locator('.usertxt').first.evaluate("e=>getComputedStyle(e).fontSize")
                if applied!='36px' or info.locator('.usertxt').count()!=1:
                    raise ValueError('원문 댓글 한 행의 확대 스타일을 확인하지 못했습니다.')
                bounds=info.bounding_box();ink=info.locator('.usertxt').first.bounding_box()
                if not ink or ink['width']<20 or ink['height']<20 or ink['x']<bounds['x']-1 or ink['x']+ink['width']>bounds['x']+bounds['width']+2 or ink['y']+ink['height']>bounds['y']+bounds['height']+2:
                    raise ValueError('댓글 본문이 행 캡처 안에 들어오지 않습니다.')
                nick=info.locator('.cmt_nickbox').first
                if nick.count() and 'blur(' not in nick.evaluate('e=>getComputedStyle(e).filter'):
                    raise ValueError('닉네임 가림을 확인하지 못했습니다.')
                info.screenshot(path=str(folder/name),timeout=10000)
                assets.append({'text':target['raw'],'file':'comment_rows/'+name,
                               'origin':'actual-source-row-screenshot'})
            except Exception:
                S.log('댓글 한 행 캡처를 사용하지 못해 원본 형식 재배치를 사용합니다.')
            finally:
                info.evaluate("e=>e.classList.remove('shorts-original-comment')")
            break
    S.atomic_json(folder/'index.json',assets)
    return assets


def capture(post,stop):
    parsed=validate(post['url'])
    gallery=parse_qs(parsed.query)['id'][0]
    final=S.SOURCE/date.today().isoformat()/f"{safe_name(gallery)}_{post['no']}_{safe_name(post['title'])}"
    if (final/'post.json').exists():
        meta=json.loads((final/'post.json').read_text(encoding='utf-8'))
        if 'comments' not in meta or not meta.get('comment_assets'):
            with Browser() as page:
                response=page.goto(post['url'],wait_until='domcontentloaded');guard(page,response)
                try:page.wait_for_selector('.cmt_list > li .usertxt',timeout=6000)
                except BrowserTimeout:pass
                if 'comments' not in meta:meta['comments']=comment_texts(page)
                meta['comment_assets']=snapshot_comments(page,final,meta)
                S.atomic_json(final/'post.json',meta)
        return S.add_post(final)
    temp=final.with_name(final.name+'.collecting')
    temp.mkdir(parents=True,exist_ok=True)
    (temp/'media').mkdir(exist_ok=True)
    with Browser() as page:
        response=page.goto(post['url'],wait_until='domcontentloaded');guard(page,response)
        page.wait_for_selector('.write_div',timeout=15000)
        try:
            page.wait_for_selector('.cmt_list > li .usertxt',timeout=6000)
        except BrowserTimeout:
            pass
        if page.locator('.write_div iframe[src*="youtube"],.write_div iframe[src*="youtu.be"]').count():
            raise ValueError('유튜브 임베드 글은 수집 대상에서 제외했습니다.')
        page.wait_for_timeout(1200)
        # Trigger normal lazy loading, without bypassing a site access challenge.
        height=page.evaluate('document.body.scrollHeight')
        for y in range(0,min(height,40000),700):
            if stop.is_set():raise Cancelled()
            page.evaluate('(y)=>window.scrollTo(0,y)',y);page.wait_for_timeout(120)
        media=page.evaluate('''() => [...document.querySelectorAll('.write_div img,.write_div video,.write_div iframe')]
          .map((e,i)=>({tag:e.tagName,src:e.currentSrc||e.src||e.querySelector('source')?.src||'',i:i+1}))''')
        downloads=[];failures=[];mapping={}
        for item in media:
            if stop.is_set():raise Cancelled()
            try:
                url=urljoin(post['url'],item['src'])
                if 'gfycat.com' in (urlparse(url).hostname or ''):
                    archived=page.request.get('https://archive.org/wayback/available?url='+quote(url,safe=''),timeout=20000)
                    closest=archived.json().get('archived_snapshots',{}).get('closest',{}) if archived.ok else {}
                    if not closest.get('available'):raise ValueError('종료된 Gfycat 원본의 보관본을 찾지 못했습니다.')
                    url=closest['url'].replace('/web/','/web/',1)
                    url=re.sub(r'/web/(\d+)(?:id_)?/',r'/web/\1id_/',url)
                if item['tag']=='IFRAME':
                    # DC movie pages expose an HTML5 source in their embedded document.
                    response=page.request.get(url,timeout=30000)
                    html=response.text()
                    match=re.search(r'(?:src|srcUrl)\s*[:=]\s*[\'"]([^\'"]+\.mp4[^\'"]*)',html)
                    if not match:raise ValueError('임베드 영상 원본을 찾지 못했습니다.')
                    url=urljoin(url,match[1].replace('\\/','/'))
                response=page.request.get(url,headers={'Referer':post['url']},timeout=35000)
                if response.status in (403,429):raise Blocked('미디어 서버의 접근 제한으로 멈췄습니다.')
                if not response.ok:raise ValueError(f'미디어 HTTP {response.status}')
                data=response.body();suffix=ext(data,response.headers.get('content-type',''))
                dest=temp/'media'/f"{item['i']:02}{suffix}";dest.write_bytes(data)
                if suffix in ('.gif','.webp'):
                    with Image.open(dest) as im:animated=getattr(im,'n_frames',1)>1
                    if animated:
                        mp4=dest.with_suffix('.mp4')
                        run([FF,'-y','-i',dest,'-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2',
                             '-an','-c:v','libx264','-crf','18',mp4],stop)
                        dest=mp4
                downloads.append(str(dest.relative_to(temp)))
                mapping[item['i']]=dest.suffix in ('.mp4','.webm')
            except Blocked:raise
            except Cancelled:raise
            except Exception as e:failures.append(str(e))
        if media and not downloads:raise ValueError('미디어를 받지 못했습니다. 완성 원본으로 등록하지 않습니다.')
        meta=page.evaluate('''() => ({title:document.querySelector('.title_subject')?.innerText.trim()||'',
          body:document.querySelector('.write_div')?.innerText.trim()||''})''')
        meta['comments']=comment_texts(page)
        # DOM-order text and animations are retained for guide-type posts.
        meta['flow']=page.evaluate('''() => {
          const root=document.querySelector('.write_div'), out=[];let idx=0;
          function walk(n){if(n.nodeType===3){let v=n.textContent.trim();if(v)out.push({t:'text',v});return;}
            if(['IMG','VIDEO','IFRAME'].includes(n.tagName)){out.push({t:'media',idx:++idx});return;}
            for(const c of n.childNodes)walk(c);}
          walk(root);return out; }''')
        meta['flow']=[it for it in meta['flow'] if it['t']=='text' or mapping.get(it.get('idx'))]
        # Hide animated assets only in the body capture so the same GIF is not shown twice.
        moving=[str(i) for i,yes in mapping.items() if yes]
        page.evaluate('''(moving)=>{let i=0;for(const e of document.querySelectorAll('.write_div img,.write_div video,.write_div iframe')){
            i++;if(moving.includes(String(i)))e.style.display='none';}}''',moving)
        page.add_style_tag(content='''
          .gall_writer .nickname,.gall_writer .ip,.gall_writer .writer_nikcon,
          .cmt_nickbox,.reply_nickbox {filter:blur(8px)!important}
          .gallview_head,.writing_view_box,.comment_box{width:800px!important;max-width:800px!important;}
          .write_div img{max-width:100%!important;height:auto!important}
        ''')
        meta['comment_assets']=snapshot_comments(page,temp,meta)
        shots={}
        for name,selector in [('01_title','.gallview_head'),('02_body','.writing_view_box'),('03_comments','.comment_box')]:
            loc=page.locator(selector).first
            if loc.count():
                try:
                    p=temp/(name+'.png');loc.screenshot(path=str(p),timeout=10000);shots[name]=split(p)
                except Exception:
                    if name=='02_body':raise ValueError('본문 캡처에 실패했습니다.')
        if not shots.get('02_body') and not downloads:raise ValueError('저장할 본문이 없습니다.')
        meta.update(no=post['no'],url=post['url'],shots=shots,media=downloads,media_errors=failures)
        S.atomic_json(temp/'post.json',meta)
    if final.exists():raise ValueError('같은 이름의 원본 폴더가 이미 있습니다. 기존 파일을 확인하세요.')
    os.replace(temp,final)
    return S.add_post(final)
