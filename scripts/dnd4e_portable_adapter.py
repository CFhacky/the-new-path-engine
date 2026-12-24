"""Portable 4e statblock intake (early and late layouts). No rules conversion.
Returns zero-based, half-open spans of the ORIGINAL line array.
"""
import re
LEVEL=re.compile(r'^\s*Level\s+(\d+)\s+(.+?)\s*$',re.I)
ROLE=re.compile(r'^(?:(?:Elite|Solo|Standard)\s+)?(?:Artillery|Brute|Controller|Lurker|Skirmisher|Soldier|Minion)(?:\s+(?:Artillery|Brute|Controller|Lurker|Skirmisher|Soldier))?(?:\s*\(Leader\))?$',re.I)
TYPE=re.compile(r'^\s*(?:Tiny|Small|Medium|Large|Huge|Gargantuan)\s+\S.*$',re.I)
SCORE=re.compile(r'\b(Str|Dex|Con|Int|Wis|Cha)\s*(\d+)\s*\(([+\-]{0,2}\d+)\)',re.I)
PAGE=re.compile(r'^\s*## \[PDF page \d+\]\s*$')
FIELD=re.compile(r'^\s*(?:Alignment|Languages?|Skills|Equipment|Possessions)\b',re.I)
def detect(lines,pages,book):
    headers=[]
    for i,line in enumerate(lines):
        m=LEVEL.fullmatch(line)
        if not m:continue
        j=i-1
        while j>=0 and pages[j]==pages[i] and not lines[j].strip():j-=1
        if j<0 or pages[j]!=pages[i] or PAGE.match(lines[j]):continue
        headers.append((j,i,m))
    for n,(start,header,m) in enumerate(headers):
        role=m.group(2).strip()
        if not ROLE.fullmatch(role):continue
        page=pages[header]
        end=next((i for i in range(header+1,len(lines)) if pages[i]!=page),len(lines))
        if n+1<len(headers):end=min(end,headers[n+1][0])
        block='\n'.join(lines[start:end])
        ty=next((line.strip() for line in lines[header+1:min(end,header+7)] if TYPE.match(line)),None)
        hp=re.search(r'\bHP\s*(\d+)([A-Za-z]?)\b',block,re.I)
        defs={k:int(v) for k,v in re.findall(r'\b(AC|Fortitude|Reflex|Will)\s*(\d+)\b',block,re.I)}
        if not ty or not hp or len(defs)!=4:continue
        # Truncate tail after character scores and attached metadata, not before powers.
        scores={k.title():int(v) for k,v,_ in SCORE.findall(block)}
        lastscore=max((i for i in range(header+1,end) if SCORE.search(lines[i])),default=-1)
        if lastscore>=0 and len(scores)==6:
            k=lastscore+1
            while k<end:
                if not lines[k].strip():k+=1;continue
                if FIELD.match(lines[k]):k+=1;continue
                break
            end=k
        while end>header+1 and not lines[end-1].strip():end-=1
        block='\n'.join(lines[start:end])
        warnings=[]
        if hp[2]:warnings.append('HP number has trailing source character: '+hp[2])
        if len(scores)!=6:warnings.append('incomplete or interleaved ability scores')
        if re.search(r'(?m)^\s*Level\s+\d+', '\n'.join(lines[header+1:end]),re.I):warnings.append('multiple headers in span')
        xp=re.search(r'\bXP\s*([\d,]+)',block,re.I)
        blood=re.search(r'\bBloodied\s*(\d+)',block,re.I)
        init=re.search(r'\bInitiative\s*([+-]?\d+)',block,re.I)
        yield dict(name=lines[start].strip(),start=start,end=end,page=page,source_level=int(m[1]),source_role=role,source_type=ty,hp=int(hp[1]),bloodied=int(blood[1]) if blood else None,defenses=defs,scores=scores,xp=int(xp[1].replace(',','')) if xp else None,initiative=int(init[1]) if init else None,warnings=warnings,review_state='source_candidate_requires_review')
