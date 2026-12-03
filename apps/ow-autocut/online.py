"""Per-job glossary refresh + metered search for uncertain names.

Only entity candidates/known team names are sent; never audio/video/full transcript.
Search snippets are labelled as snippets, not as a successful page read.
Remote text is data only: no commands, URLs outside allowlist, or code execution.
"""
from html.parser import HTMLParser
import gzip
import html
import difflib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlparse, urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from core import save_json
from glossary import normalize,entries
from media import Cancelled

ALLOWED={'overwatch.blizzard.com','news.blizzard.com','owtics.gg','app.owtics.gg','namu.wiki','liquipedia.net'}
UA='OWAutoCut/0.2.0 (local Overwatch subtitle glossary)'

def search_key():
    value=os.environ.get('BRAVE_SEARCH_API_KEY','').strip()
    if value:return value
    try:
        import keyring
        return keyring.get_password('OWAutoCut','brave_search') or ''
    except Exception:return ''

def set_search_key(value):
    import keyring
    if value:keyring.set_password('OWAutoCut','brave_search',value.strip())
    else:
        try:keyring.delete_password('OWAutoCut','brave_search')
        except keyring.errors.PasswordDeleteError:pass

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        target=urlparse(newurl)
        if target.scheme!="https" or target.hostname!=urlparse(req.full_url).hostname:
            raise ValueError("외부 도메인 리디렉션 차단")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(url,headers=None,limit=2_000_000):
    request=Request(url,headers={'User-Agent':UA,'Accept-Encoding':'gzip',**(headers or {})})
    with build_opener(SafeRedirect()).open(request,timeout=12) as response:
        # Restrict redirects too: a result must not point to arbitrary/local hosts.
        host=urlparse(response.url).hostname
        if host not in ALLOWED|{'api.search.brave.com'}:raise ValueError('허용되지 않은 리디렉션')
        data=response.read(limit+1)
        if len(data)>limit:raise ValueError('문서 크기 제한 초과')
        if response.headers.get('Content-Encoding')=='gzip':
            data=gzip.decompress(data)
            if len(data)>limit*3:raise ValueError('압축 해제 문서 크기 제한 초과')
        return data.decode('utf-8',errors='replace')

class TeamRosterParser(HTMLParser):
    """Read only player/staff links under the role headings on an OWTICS team page."""
    ROLES={'tank','damage','support','staff','돌격','공격','지원','지원가','스태프'}
    def __init__(self):
        super().__init__();self.heading=None;self.active_role='';self.anchor=None;self.players=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('h2','h3','h4'):self.heading=[tag,[]]
        if tag=='a':
            href=dict(attrs).get('href','')
            if re.search(r'/esports/player/[a-z0-9-]+/?$',href,re.I):self.anchor=[href,[]]
    def handle_data(self,value):
        if self.heading is not None:self.heading[1].append(value)
        if self.anchor is not None:self.anchor[1].append(value)
    def handle_endtag(self,tag):
        if self.heading is not None and tag==self.heading[0]:
            heading=normalize(' '.join(self.heading[1]));self.heading=None
            if tag=='h2':self.active_role=''
            elif tag in ('h3','h4'):self.active_role=heading if heading in self.ROLES else ''
        if tag=='a' and self.anchor is not None:
            href,parts=self.anchor;self.anchor=None
            if not self.active_role:return
            label=' '.join(' '.join(parts).split())
            label=re.sub(r'^[A-Z0-9]{2,4}\s+[A-Z]{2}\s+','',label)
            name=label.split(' ',1)[0].strip('.,:()[]') if label else ''
            slug=href.rstrip('/').rsplit('/',1)[-1]
            if len(name)>=2 and name.lower() not in {'coach','manager','staff','tank','damage','support'}:
                self.players.append(dict(name=name,slug=slug,role=self.active_role))


class HeroParser(HTMLParser):
    def __init__(self):super().__init__();self.link=None;self.text=[];self.items=[]
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if tag=='a' and re.fullmatch(r'/heroes/[a-z0-9-]+/?',values.get('href','')):
            self.link=values['href'];self.text=[]
    def handle_data(self,value):
        if self.link:self.text.append(value)
    def handle_endtag(self,tag):
        if tag=='a' and self.link:
            name=' '.join(self.text).replace(' 신규','').strip()
            if 1<len(name)<35:self.items.append((name,self.link))
            self.link=None

def title_entity(title):
    title=html.unescape(re.sub('<[^>]+>','',title))
    # Do not treat an article headline or tournament page as a person.
    value=re.split(r'\s[—–|]\s| - 나무위키| - Liquipedia',title)[0].strip()
    value=re.sub(r'\s*\((?:오버워치|프로게이머|선수)\)\s*$','',value)
    if '/' in value or len(value)>32 or len(value)<2:return None
    if any(x in value.lower() for x in ('2026','2025','stage','시즌','대회','roster','champions','패치','update','순위')):return None
    if not re.fullmatch(r'[A-Za-z0-9가-힣À-ž .:_\-]+',value):return None
    return value

STOPWORDS={'그런데','그리고','하지만','그래서','이렇게','저렇게','진짜','지금','사실','그냥','아니','이거','저거','그러니까','왜냐하면','그러면','하는','있어요','없어요','합니다','입니다','같아요','이제','너무','계속','조금','약간','오늘','이번','아무튼','뭔가','있는데','없는데','생각','이렇게','어떻게','상대','우리','이쪽','저쪽','때문에','선수','경기','이렇게'}

def unknown_candidates(segments,dictionary,limit=3):
    known={normalize(a) for e in entries(dictionary) for a in [e['canonical']]+e.get('aliases',[])}
    candidates=[]
    for seg in segments:
        words=seg.words or []
        for index,w in enumerate(words):
            term=re.sub(r'[^가-힣A-Za-z0-9]','',w.word).strip()
            # Prefer explicit name context. Low-confidence ordinary words are
            # too noisy for a proper-noun review list, so only keep them when
            # they resemble a known roster/hero/team term.
            next_word=words[index+1].word.strip() if index+1<len(words) else ''
            previous=words[index-1].word.strip() if index else ''
            name_context=(any(next_word.startswith(x) for x in ('선수','코치','감독','팀','영웅','히어로'))
                          or any(previous.endswith(x) for x in ('선수','코치','감독','팀')))
            for suffix in ('선수는','선수가','선수','코치','감독','한테서','한테','에게','에서','으로','부터','까지','은','는','가','이','를','을','의','도','와','과'):
                if term.endswith(suffix) and len(term)>len(suffix)+1:
                    term=term[:-len(suffix)];name_context=True;break
            normalized=normalize(term)
            if not 2<=len(term)<=16 or term in STOPWORDS or normalized in known:continue
            close_to_known=any(abs(len(normalized)-len(name))<=2 and
                               difflib.SequenceMatcher(None,normalized,name).ratio()>=.72
                               for name in known if len(name)>=3)
            if not name_context and not (w.probability<.35 and close_to_known):continue
            candidates.append((w.probability,term))
    return list(dict.fromkeys(t for _,t in sorted(candidates)))[:limit]

class OnlineGlossary:
    def __init__(self,dictionary,cfg,output,stop,log):
        self.dictionary=dictionary;self.cfg=cfg;self.output=Path(output);self.stop=stop;self.log=log
        self.records=[];self.queries=0;self.seen=set();self.disabled=False;self.last_request=0
        self.key=search_key() if cfg.online_lookup else ''
        self.robots={};self.blocked=set()
        profile=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'OWAutoCut'
        self.cache_path=profile/'web_entities.json'
        try:self.cache=json.loads(self.cache_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.cache={}

    def record(self,**value):
        self.records.append({'checked_at':time.strftime('%Y-%m-%dT%H:%M:%S%z'),**value})
        save_json(self.output/'online_sources.json',self.records)

    def public_page(self,url):
        parsed=urlparse(url);host=parsed.hostname
        if parsed.scheme!='https' or host not in ALLOWED:raise ValueError('문서 도메인 제한')
        # Liquipedia disallows generated HTML scraping: search evidence only here.
        if host=='liquipedia.net':raise ValueError('Liquipedia HTML 자동 수집 제외: 검색 결과만 참고')
        if host in self.blocked:raise ValueError('이 작업에서 접근 차단된 사이트')
        if host not in self.robots:
            try:
                rp=RobotFileParser();rp.parse(fetch('https://'+host+'/robots.txt').splitlines());self.robots[host]=rp
            except Exception:
                self.blocked.add(host);raise ValueError('robots.txt 확인 실패: 본문 수집 생략')
        if not self.robots[host].can_fetch(UA,url):raise ValueError('robots.txt 수집 제한: 본문 수집 생략')
        delay=max(0,2-(time.monotonic()-self.last_request))
        if self.stop.wait(delay):raise Cancelled()
        self.last_request=time.monotonic()
        try:return fetch(url)
        except Exception:
            self.blocked.add(host);raise

    def refresh(self,context=''):
        if not self.cfg.online_lookup:
            self.record(status='disabled');return
        self.log('온라인 사전 확인: 공식 영웅 목록 및 관련 대회 용어')
        url='https://overwatch.blizzard.com/ko-kr/heroes/'
        try:
            p=HeroParser();p.feed(self.public_page(url))
            if len(p.items)<20:raise ValueError('영웅 목록 형식 변경 또는 불완전한 응답')
            for name,path in p.items:self.add(name,url='https://overwatch.blizzard.com/ko-kr'+path,verified=True,category='hero')
            self.record(status='page_read',url=url,entity_count=len(p.items))
        except Cancelled:raise
        except Exception as exc:self.record(status='refresh_failed',url=url,error=str(exc)[:300])
        teams=self._teams_in_context(context)
        for team in teams[:3]:self.refresh_team_roster(team,context)
        if not self.key:
            self.log('온라인 이름 검색 API 키 미설정. OWTICS 로스터 확인 결과와 기본 사전으로 계속합니다.')
            self.record(status='search_unavailable',reason='Brave Search API 키 미설정');return
        for team in teams[:3]:self.lookup(team['canonical'])

    def _teams_in_context(self,context):
        raw=str(context).lower();compact=normalize(raw)
        def has(value):
            term=normalize(str(value))
            if not term:return False
            if term.isascii() and term.isalnum() and len(term)<=3:
                return bool(re.search(rf'(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])',raw))
            return term in compact
        return [entry for entry in entries(self.dictionary)
                if entry.get('category')=='team' and any(has(v) for v in [entry['canonical']]+entry.get('aliases',[]))]

    def refresh_team_roster(self,team,context=''):
        aliases=[team['canonical']]+team.get('aliases',[])
        def has(value):
            term=normalize(str(value));raw=str(context).lower()
            if term.isascii() and term.isalnum() and len(term)<=3:
                return bool(re.search(rf'(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])',raw))
            return bool(term and term in normalize(raw))
        urls=[]
        for item in entries(self.dictionary):
            if item.get('category')!='player_or_staff':continue
            if not any(has(value) for value in item.get('team_context',[])):continue
            url=item.get('source','')
            if '/esports/team/' in url and url not in urls:urls.append(url)
        if not urls:return False
        url=urls[0]
        try:
            parser=TeamRosterParser();parser.feed(self.public_page(url))
            players=list({normalize(item['name']):item for item in parser.players}.values())
            if len(players)<3:raise ValueError('현재 로스터 링크를 충분히 읽지 못했습니다.')
            team_names=[str(v) for v in aliases if str(v).strip()]
            members=[]
            for player in players:
                name=player['name'];members.append(name)
                item=next((e for e in entries(self.dictionary)
                           if normalize(name) in {normalize(e.get('canonical','')),
                               *(normalize(a) for a in e.get('aliases',[]))}),None)
                if item is None:
                    item=dict(canonical=name,aliases=[player['slug']],category='player_or_staff',
                              team_context=team_names,priority=19,source=url,
                              source_type='owtics_live_roster',checked=time.strftime('%Y-%m-%d'))
                    self.dictionary.setdefault('entries',[]).append(item)
                else:
                    item['team_context']=list(dict.fromkeys(item.get('team_context',[])+team_names))
                    item['roster_source']=url;item['roster_checked']=time.strftime('%Y-%m-%d')
                    aliases_now=item.setdefault('aliases',[])
                    if player['slug'] not in aliases_now and player['slug']!=item.get('canonical'):
                        aliases_now.append(player['slug'])
            live=self.dictionary.setdefault('_live_rosters',{})
            for value in aliases:
                live[normalize(value)]=members
            self.record(status='roster_page_read',team=team['canonical'],url=url,
                        entity_count=len(players),members=members)
            self.log(f'현재 팀 로스터 확인: {team["canonical"]} · {len(players)}명')
            return True
        except Cancelled:raise
        except Exception as exc:
            self.record(status='roster_refresh_failed',team=team['canonical'],url=url,error=str(exc)[:240])
            self.log(f'팀 로스터 온라인 확인 실패: {team["canonical"]} · 기본 사전으로 계속합니다.')
            return False

    def add(self,name,url,verified=False,category='web_candidate'):
        existing=next((e for e in entries(self.dictionary) if e['canonical']==name),None)
        if existing:return
        self.dictionary.setdefault('entries',[]).append(dict(canonical=name,aliases=[],category=category,
                priority=5,source=url,source_type='page_verified' if verified else 'search_candidate'))

    def lookup(self,term):
        if self.stop.is_set():raise Cancelled()
        if not self.cfg.online_lookup or not self.key or self.disabled or term in self.seen:return []
        self.seen.add(term)
        if self.queries>=self.cfg.search_budget:
            self.record(status='budget_reached',term=term);return []
        # Recheck each new job; only repeated queries within this job are skipped.
        self.queries+=1
        query=f'오버워치 {term} (site:owtics.gg OR site:namu.wiki OR site:liquipedia.net OR site:overwatch.blizzard.com)'
        self.log(f'온라인 고유명사 검색 {self.queries}/{self.cfg.search_budget}: {term}')
        delay=max(0,1.2-(time.monotonic()-self.last_request))
        if self.stop.wait(delay):raise Cancelled()
        self.last_request=time.monotonic()
        try:
            url='https://api.search.brave.com/res/v1/web/search?'+urlencode({'q':query,'count':8,'search_lang':'ko','country':'KR'})
            data=json.loads(fetch(url,{'X-Subscription-Token':self.key}))
        except Exception as exc:
            # No retry storm on billing/auth/rate-limit errors. Never log API key.
            self.disabled=True;self.record(status='search_failed',term=term,error=str(exc).replace(self.key,'[redacted]')[:200]);return []
        found=[]
        for result in data.get('web',{}).get('results',[])[:8]:
            link=result.get('url','');host=urlparse(link).hostname
            if host not in ALLOWED:continue
            name=title_entity(result.get('title',''))
            # Require Overwatch relevance in URL/title/description, even if the
            # same nickname appears in another game. Store only short evidence.
            description=html.unescape(re.sub('<[^>]+>','',result.get('description','')))
            evidence=(link+' '+result.get('title','')+' '+description).lower()
            if not any(x in evidence for x in ('overwatch','오버워치','owcs','owtics.gg')):continue
            status='search_snippet';verified=False;note=''
            if name and len(found)<3 and host!='liquipedia.net':
                try:
                    body=self.public_page(link)
                    visible=html.unescape(re.sub('<[^>]+>',' ',body))
                    verified=normalize(name) in normalize(visible)
                    status='page_read' if verified else 'page_unconfirmed'
                except Cancelled:raise
                except Exception as exc:note=str(exc)[:160]
            self.record(status=status,term=term,url=link,title=result.get('title','')[:150],snippet=description[:220],note=note)
            if name:
                found.append(dict(name=name,url=link,verified=verified))
                self.add(name,link,verified)
        # Candidates remain hints for audio re-decoding, never forced corrections.
        self.cache[term]={'time':time.time(),'entities':found}
        self.cache_path.parent.mkdir(parents=True,exist_ok=True);save_json(self.cache_path,self.cache)
        return [e['name'] for e in found]
