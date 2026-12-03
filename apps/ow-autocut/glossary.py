"""Bounded glossary retrieval, not model fine-tuning or fuzzy text replacement."""
import difflib
import re

def normalize(text):return re.sub(r'[^a-z0-9가-힣]','',text.lower())

def entries(dictionary):
    if dictionary.get('entries'):return dictionary['entries']
    return [dict(canonical=t,aliases=[],category='legacy') for t in dictionary.get('terms',[])]

def select_terms(dictionary,text='',context='',limit=32):
    """Rank using exact mention, filename, then cautious fuzzy hint retrieval.
    Fuzzy matches guide a SECOND audio decode; never directly rewrite words.
    """
    spoken=normalize(text); title=normalize(context)
    tokens=[normalize(x) for x in re.findall(r'[가-힣A-Za-z0-9.]+',text)]
    live_rosters=dictionary.get('_live_rosters',{})
    matching_live=[set(normalize(x) for x in members) for team,members in live_rosters.items() if team and team in title]
    has_live_roster=bool(matching_live)
    ranked=[]
    for index,item in enumerate(entries(dictionary)):
        name=item['canonical']; aliases=[name]+item.get('aliases',[])
        score=float(item.get('priority',0))*.01
        for alias in aliases:
            n=normalize(alias)
            if not n:continue
            if len(n)>=2 and n in spoken:score=max(score,100+len(n))
            if len(n)>=2 and n in title:score=max(score,85+len(n))
            # A team match promotes its roster vocabulary without asserting a
            # permanent affiliation; source dates accompany the team_context.
            if len(n)>=3:
                for token in tokens:
                    ratio=difflib.SequenceMatcher(None,n,token).ratio()
                    if ratio>=.72:score=max(score,ratio*50)
        roster_member=any(any(alias in members for alias in [normalize(name)]+[normalize(a) for a in item.get('aliases',[])])
                          for members in matching_live)
        for team in item.get('team_context',[]):
            n=normalize(team)
            if n and n in title and (not has_live_roster or roster_member):score=max(score,70)
            # Spoken match context remains useful even for historical rosters.
            if n and n in spoken:score=max(score,82)
        ranked.append((score,-index,name))
    ranked.sort(reverse=True)
    return list(dict.fromkeys(name for _,_,name in ranked))[:limit]

def bounded_prompt(terms,tokenizer=None,max_tokens=180,max_chars=300):
    prefix='오버워치 경기 해설: '
    chosen=[]
    for term in terms:
        trial=prefix+', '.join(chosen+[term])
        if tokenizer is not None:
            encoded=tokenizer.encode(trial)
            count=len(encoded.ids if hasattr(encoded,"ids") else encoded)
            if count>max_tokens:continue
        elif len(trial)>max_chars:continue
        chosen.append(term)
    return prefix+', '.join(chosen),chosen

