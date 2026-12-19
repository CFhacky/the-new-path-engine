"""Rescue after a carrier falls on the tow walk. Separate trial; reads the recorded
crossing states, never writes to the recorded files. Own random streams ('rescue', ...)."""
import sys,json,collections
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'crossfire'))
from fire import *          # way(), rng(), missile(), low, f, history. Importing writes nothing.
OUT=str(HERE/'results.json')
AID=[10,6]                  # First Aid: trained at 10 / untrained default 6 (3d6 roll-under, hybrid fieldwork)
def bleed(g,hp):
    """10-contacts 'The fallen': -1..-9 roll d100, 1-10 stabilise, else lose 1 HP. Returns (hp,stable,roll)."""
    if hp==0: return hp,True,None
    if hp<=-10: return hp,False,None
    x=g.randint(1,100)
    return (hp,True,x) if x<=10 else (hp-1,False,x)
def visible(pos,i,breach):
    if pos in (0,40): return False
    if pos==20 and i in (0,2,4,6) and not breach: return False
    return True
def shoot(g,r,state,pos,i,breach):
    st=dict(state); st['ac']+=4 if pos in (10,30) or i%2 or breach else 0
    with f.using_dice(lambda s:g.randint(1,s)):
        rr=f.resolve_round(dict(round_number=r,attacker=dict(name='Bow',bab=2,attack_bonus=2,
            weapon=dict(name='light crossbow',dice='1d8',threat_range=19,dmg_type='piercing')),targets=[st]))
    new=rr['defenders'][state['name']]; new['ac']=state['ac']; return new
def rescue(i,j,screen,breach,policy,aid):
    v=way(i,j,screen,breach)
    if v['safe']: return None
    row=history[i]; team=row['crew']; old=row['fight']
    lead=v['carrier']; hand=v['hand']
    third=next((n for n in team[1:] if n!=hand and old['out'][n]=='home'),None)
    who=third or hand
    resc=dict(old['states'][who])  # current wounds carried from the site fight
    k=('rescue',i,j,screen,breach)
    hp=v['hp']; fpos=v['position']; fr=v['events'][-1][0]
    arrows=v['arrows']; slots=v['slots']; shut=screen and any(e[2]=='drop shutter' for e in v['events'])
    stable=hp==0; dead=hp<=-10
    rpos=0; home=0 if fpos<=20 else 40   # rescuer starts in shelter at 0; drags to the nearer shelter, ties go back
    rfall=99; rstable=False; state='waiting'; log=[]; ferry_gone=False; rdown=False; carried=0
    order=[n for n in v['order'] if n in (lead,hand,'Bow','Mage')]
    for r in range(fr,60):
        if r>5: ferry_gone=True
        for n in order:
            if r==fr and order.index(n)<=order.index(next(e[1] for e in reversed(v['events']) if len(e)==6)): continue
            g=rng(k,r,n)
            if n==lead:
                if r>fr and not stable and not dead:
                    hp,stable,x=bleed(g,hp); dead=hp<=-10; log.append([r,'bleed',x,hp,stable])
                continue
            if n in ('Bow','Mage'):
                if ferry_gone or rdown or not visible(rpos,i,breach) or state=='waiting' or state=='done': continue
                if n=='Mage':
                    if shut or not slots: continue
                    slots-=1; m=missile(g,low); resc['hp']-=m['damage']; log.append([r,'Mage',m['damage'],resc['hp']])
                else:
                    if not arrows: continue
                    arrows-=1; before=resc['hp']; resc=shoot(g,r,resc,rpos,i,breach); log.append([r,'Bow',before-resc['hp'],resc['hp']])
                if resc['hp']<=0 and not rdown: rdown=True; rfall=r; rstable=resc['hp']==0; log.append([r,'rescuer down',rpos])
                continue
            # rescuer acts in the hand's initiative slot
            if n==hand and rdown:
                if r>rfall and -10<resc['hp']<0 and not rstable:
                    resc['hp'],rstable,x=bleed(g,resc['hp']); log.append([r,'rescuer bleeds',x,resc['hp'],rstable])
                continue
            if n!=hand or state=='done': continue
            if state=='waiting':
                if policy=='wait' and not ferry_gone: continue
                state='out'
            if dead: state='done'; log.append([r,'reaches a corpse' if rpos==fpos else 'turns back',rpos]); continue
            if state=='out':
                step=20; rpos=min(fpos,rpos+step) if rpos<fpos else rpos; log.append([r,'walk',rpos])
                if rpos==fpos: state='aid' if not stable else 'carry'
                continue
            if state=='aid':
                x=[g.randint(1,6) for _ in range(3)]; ok=sum(x)<=min(aid,16) and sum(x)<17
                log.append([r,'first aid',x,ok])
                if ok: stable=True; state='carry'
                continue
            if state=='carry':
                tgt=home; rpos=max(tgt,rpos-10) if tgt<rpos else min(tgt,rpos+10); fpos=rpos; log.append([r,'drag',rpos])
                if rpos==tgt: state='done'
                continue
        if state=='done' or (rdown and (stable or dead) and ferry_gone and (rstable or resc['hp']<=-10)): break
        if dead and state in ('waiting',) and ferry_gone: pass
    alive=not dead
    return dict(job=i+1,screen=screen,breach=breach,policy=policy,aid=aid,fall_round=fr,fall_pos=v['position'],fall_hp=v['hp'],
                carrier_alive=alive,carrier_sheltered=state=='done' and alive,end=home if state=='done' else fpos,
                rescuer=who,rescuer_hp=resc['hp'],rescuer_down=rdown,rescuer_dead=resc['hp']<=-10,log=log)
res=[]
cases=[(i,b,False) for i in range(8) for b in (False,True)]+[(i,b,True) for i in (0,2,4,6) for b in (False,True)]
for i,b,br in cases:
    for j in range(1,201):
        for p in ('wait','go'):
            for a in AID:
                z=rescue(i,j,b,br,p,a)
                if z: z['run']=j; res.append(z)
json.dump(res,open(OUT,'w'),indent=0)
c=collections.defaultdict(collections.Counter)
for z in res:
    key=(z['policy'],z['aid'])
    c[key]['falls']+=1; c[key]['alive']+=z['carrier_alive']; c[key]['sheltered']+=z['carrier_sheltered']; c[key]['rescuer down']+=z['rescuer_down']; c[key]['rescuer dead']+=z['rescuer_dead']
    if z['fall_hp']<0 and z['fall_hp']>-10: c[key]['dying at fall']+=1; c[key]['dying saved']+=z['carrier_alive']
nohelp=0
for z in res:
    if z['policy']!='wait' or z['aid']!=10: continue
    i=z['job']-1; v=way(i,z['run'],z['screen'],z['breach']); hp=v['hp']; r=z['fall_round']
    while -10<hp<0:
        r+=1
        if rng(('rescue',i,z['run'],z['screen'],z['breach']),r,v['carrier']).randint(1,100)<=10: break
        hp-=1
    nohelp+=hp>-10
summary={'no help, same bleeding dice':nohelp}
for k,v in sorted(c.items()): print(k,dict(v)); summary[' '.join(map(str,k))]=dict(v)
print('no help',nohelp)
json.dump(summary,open(str(HERE/'summary.json'),'w'),indent=1)

by=collections.defaultdict(collections.Counter)
for z in res:
    if z['aid']!=10: continue
    by[(str(z['job'])+(' breach' if z['breach'] else ''),'shutter' if z['screen'] else 'rope',z['policy'])].update(falls=1,alive=z['carrier_alive'])
json.dump({' | '.join(k):dict(v) for k,v in sorted(by.items())},open(OUT.replace('.json','_by_job.json'),'w'),indent=1)
for k,v in sorted(by.items()): print(k,dict(v))
