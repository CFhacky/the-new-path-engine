"""Private standalone simulations. No writes to the campaign."""
from pathlib import Path
import sys,os,random,json,secrets,hashlib,collections
base=Path(__file__).resolve().parent
home=Path(os.environ.get('LOCALAPPDATA',''))/'NewPathGM'
root=Path(os.environ['NEW_PATH_ROOT']) if 'NEW_PATH_ROOT' in os.environ else home/'releases'/json.loads((home/'active.json').read_text('utf-8-sig'))['revision']
sys.path.insert(0,str(root))
from scripts import combat_spells as spells,fused_round as f
def load(n):return json.loads((base/n).read_text('utf-8-sig'))
def save(n,d):(base/n).write_text(json.dumps(d,ensure_ascii=False,indent=1),'utf8')
key=base/'seed.txt'
if not key.exists():key.write_text(secrets.token_hex(24))
seed=key.read_text().strip()
def rng(*k):return random.Random(seed+repr(k))
def profile(n,level,slot,**kw):
 return spells.compile_spell(n,level,spell_level=slot,concentration=level+5,cost={'slot':1},**kw)
rules=[profile('Magic Missile',3,1),profile('Magic Missile',15,1),profile('Cone of Cold',15,5,dc=21),profile('Polar Ray',15,8,attack=12)]
low,high,cone,polar=[r[0]['effects'][0] for r in rules]
history=load('../melee/journeys.json')['hybrid contact']
def dice(g,n=1,s=6):return [g.randint(1,s) for _ in range(n)]
def d(g):return g.randint(1,20)
def savecheck(g,bonus,dc):
 x=d(g);return x,f.d20_success(x,x+bonus,dc,True)
def attack(g,bonus,ac,die,count,extra=0,hy=0,dr=0,resist=0,mod=0,threat=20,immune=False):
 x=d(g);_,hit,t=f.attack_roll(x,bonus,ac,threat,immune,True)
 log=dict(d20=x,bonus=bonus,ac=ac,damage=0)
 if not hit:return log
 crit=False
 if t:
  y=d(g);crit=f.d20_success(y,y+bonus,ac,True);log.update(confirm=y,critical=crit)
 if hy and not crit:
  ds=dice(g,3);ok=f.defense_contest(hy,sum(ds),False,True)[1];log.update(dodge=ds,target=hy,evaded=ok)
  if ok:return log
 rolls=dice(g,count*(1+crit)+extra,die)
 log.update(dice=rolls,damage=f.typed_damage(max(0,sum(rolls)+mod*(1+crit)-dr),resist))
 return log
def missile(g,m,sr=0,shield=False):
 log={'damage':0}
 if shield:return dict(log,shield=True)
 if sr:
  check=d(g);log.update(penetration=check)
  if check+m['cl']<sr:return log
 rolls=dice(g,m['packets'],4);return dict(log,dice=rolls,damage=sum(rolls)+len(rolls))
def init(k,bonuses):
 a={n:(d(rng(k,'init',n)),b,rng(k,'ties',n).getrandbits(32)) for n,b in bonuses.items()}
 return a,sorted(a,key=lambda n:(sum(a[n][:2]),a[n][1:]),reverse=True)
# All opportunities occur at a NEW way station. Do not retroactively double-charge a site.
def way(i,j,screen,breach=False):
 row=history[i];team=row['crew'];lead=team[0];old=row['fight'];runner=next((n for n in team[:0:-1] if old['out'][n]=='home'),None)
 assert old['out'][lead]=='home' and runner
 k=('stations',i,j);sheet=old['states'][lead];hp=sheet['hp'];initial=hp
 ini,order=init(k,{lead:[3,1,1,2,3,1,1,2][i],runner:2 if runner==team[1] else 1,'Bow':2,'Mage':1})
 # threshold advance and ordered cover actions
 speed=10 if i in (2,5) and row['receipt']=='full' else 20
 actor=f.Defender(**sheet);actor.multi_threat_count=0
 pos=0;arrows=3;slots=1;shut=False;ev=[];rear=old['states'][runner]['hp']
 for r in range(1,6):
  for n in order:
   if hp<=0 or pos>=40:break
   g=rng(k,r,n)
   if n==lead:
    skip=actor.begin_own_turn()
    if not skip:actor.declare_stance('Guarded')
    actor.end_own_turn()
    if skip:ev.append([r,n,'stunned',pos]);continue
    pos+=speed//2 if 'Leg' in str(actor.crippled) else speed;pos=min(40,pos);ev.append([r,n,'cross',pos]);continue
   if n==runner:
    if screen and not shut:
     shut=True;ev.append([r,n,'drop shutter',pos])
    else:ev.append([r,n,'hold rope',pos])
    continue
   if pos==0 or (pos==20 and i in (0,2,4,6) and not breach):
    ev.append([r,n,'stone pier',pos]);continue
   if n=='Mage':
    if shut or not slots:continue
    slots-=1;roll=missile(g,low);actor.hp-=roll['damage']
   else:
    if not arrows:continue
    arrows-=1
    from dataclasses import asdict
    state=asdict(actor);state['ac']+=4 if pos in (10,30) or i%2 or breach else 0
    with f.using_dice(lambda sides:g.randint(1,sides)):
     rr=f.resolve_round(dict(round_number=r,attacker=dict(name='Bow',bab=2,attack_bonus=2,weapon=dict(name='light crossbow',dice='1d8',threat_range=19,dmg_type='piercing')),targets=[state]))
    actor=f.Defender(**rr['defenders'][lead]);actor.ac=sheet['ac']
    roll=rr['strike_log'][0];roll['damage']=hp-actor.hp
   hp=actor.hp;ev.append([r,n,lead,pos,roll,hp])
  if hp<=0 or pos>=40:break
 assert 0<=arrows<=3 and slots in (0,1)
 return dict(job=i+1,initial=initial,carrier=lead,hand=runner,hand_hp=rear,init=ini,order=order,events=ev,hp=hp,position=pos,arrows=arrows,slots=slots,receipt=row['receipt'] if pos>=40 else 'stranded',safe=pos>=40)
tiers=['6 HD ','14 HD ','20 HD ','28 HD ','34 HD ']
HP=[45,133,230,378,527];AC=[18,23,30,36,43];T=[12,13,14,16,18];F=[7,11,15,20,24];R=[7,14,18,24,29];SR=[0,0,25,30,35];INI=[6,7,8,10,12]
def body(i):return dict(hp=HP[i],fort=F[i],ref=R[i],ac=AC[i],touch=T[i],sr=SR[i],fire=0)
def wound(g,t,log):
 v=log['damage'];t['hp']-=v
 if v>=50 and t['hp']>-10:
  x,ok=savecheck(g,t['fort'],15);log['massive']=[x,ok]
  if not ok:t['hp']=-10
 log['hp']=t['hp']
def flare(g,i,targets):
 rolls=dice(g,4*(i+1));dc=[15,20,24,30,35][i]
 hits={}
 for name,t,distance,clear in targets:
  if not clear or distance>20:continue
  x,ok=savecheck(g,t['ref'],dc)
  hit=dict(reflex=x,passed=ok,damage=f.typed_damage(sum(rolls)//(2 if ok else 1),t['fire']))
  wound(g,t,hit);hits[name]=hit
 return dict(dice=rolls,dc=dc,hits=hits)
def ray(g,i,t,star=False,cover=0):
 return attack(g,[8,17,24,34,42][i],t['touch']+cover,6,3*(i+1),extra=3 if star else 0,resist=t['fire'])
def slam(g,i,t):
 return attack(g,[10,21,30,42,52][i],t['ac'],6,i+1,mod=[6,10,15,21,27][i])
# Two opposing balconies. A broken bridge prevents charges. Only the shrine end is suppressed.
# Historical random-stream keys preserve the original paired dice when display names change.
legacy_keys={'Enhanced fire ray':'Star','Reinforced armour':'Ward'}
def duel(a,b,j,close=False):
 k=('rift',a,b,j);s={'Enhanced fire ray':body(a),'Reinforced armour':body(b)};s['Reinforced armour']['ac']+=4
 order0,order=init(k,{legacy_keys[n]:v for n,v in zip(s,[INI[a],INI[b]])});order0=dict(zip(s,order0.values()));order=sorted(order0,key=lambda n:(sum(order0[n][:2]),order0[n][1:]),reverse=True);ev=[]
 for r in range(1,21):
  for n in order:
   other='Reinforced armour' if n=='Enhanced fire ray' else 'Enhanced fire ray';t=s[other];i=a if n=='Enhanced fire ray' else b
   if s[n]['hp']<=0 or t['hp']<=0:break
   g=rng(k,r,legacy_keys[n]);hit=slam(g,i,t) if close else ray(g,i,t,n=='Enhanced fire ray');wound(g,t,hit);ev.append([r,n,hit])
  if min(t['hp'] for t in s.values())<=0:break
 return dict(a=a,b=b,close=close,init=order0,order=order,events=ev,state=s,winner='Enhanced fire ray' if s['Reinforced armour']['hp']<=0 else 'Reinforced armour' if s['Enhanced fire ray']['hp']<=0 else 'bell')
def cast(g,n,t):
 if n=='Missile':return missile(g,high,t['sr'])
 x=d(g)
 if x+15<t['sr']:return dict(penetration=x,damage=0)
 if n=='Polar':
  v=attack(g,polar['accuracy'],t['touch'],6,int(polar['dice'].split('d')[0]));v['penetration']=x;return v
 raw=dice(g,int(cone['value'].split('d')[0]));y,ok=savecheck(g,t['ref'],cone['dc'])
 return dict(penetration=x,dice=raw,reflex=y,passed=ok,damage=sum(raw)//(2 if ok else 1))
# Rescue under fire. Ilen blocks the landing. Pursuers at -15 and -35, wizard -55.
def press(j,reckless=False):
 k=('press',j);s={'Ilen':body(2)}
 for n,h,ac,touch,fort,rf in [('Pike',68,20,12,9,6),('Bow',44,17,14,6,8),('Mage',61,16,13,7,8),('Widow',6,11,11,1,1),('Boy',8,12,12,1,2)]:
  s[n]=dict(hp=h,ac=ac,touch=touch,fort=fort,ref=rf,fire=0)
 ini,order=init(k,dict(Ilen=8,Pike=1,Bow=4,Mage=3,Widow=1,Boy=2))
 dist={'Widow':5,'Boy':10,'Pike':15};ev=[];used=False;rounds=0;arrows=4;slots=['Polar','Cone','Missile'];left=False
 for r in range(1,7):
  rounds=r
  for n in order:
   if s[n]['hp']<=0 or s['Ilen']['hp']<=0 or left:continue
   g=rng(k,r,n);target='Ilen'
   if n in ('Widow','Boy'):
    dist[n]+=10;ev.append([r,n,'run',dist[n]]);continue
   if n=='Ilen':
    if all(dist[x]>=35 for x in ('Widow','Boy')):
     left=True;ev.append([r,n,'bar door']);break
    if reckless and not used:
     used=True;ev.append([r,n,'Daybreak',flare(g,2,[(u,s[u],v,True) for u,v in dist.items()])]);continue
    target=next((x for x in ('Mage','Pike','Bow') if s[x]['hp']>0),None)
    if not target:continue
    action='Sunray';v=ray(g,2,s[target])
   elif n=='Pike':
    dist[n]=5;action='iron club';v=attack(g,14,s[target]['ac'],8,1,mod=7)
   elif n=='Bow':
    if arrows==0:continue
    arrows-=1;action='crossbow';v=attack(g,11,s[target]['ac'],8,1,threat=19)
   else:
    if not slots:continue
    action=slots.pop(0);v=cast(g,action,s[target])
    if action=='Cone' and s['Pike']['hp']>0:
     # Cone catches Pike before Ilen. Shared damage, distinct saves even on SR failure.
     v2=v.get('dice') or dice(g,15);x,ok=savecheck(g,s['Pike']['ref'],21)
     l=dict(dice=v2,reflex=x,passed=ok,damage=sum(v2)//(2 if ok else 1));wound(g,s['Pike'],l)
     ev.append([r,n,'Cone','Pike',l])
   wound(g,s[target],v);ev.append([r,n,action,target,v])
  if left or s['Ilen']['hp']<=0:break
 return dict(init=ini,order=order,events=ev,state=s,dist=dist,safe=left,slots=slots,arrows=arrows,daybreak=used)
