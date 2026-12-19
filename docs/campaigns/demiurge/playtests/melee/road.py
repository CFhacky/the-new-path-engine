"""Offline trial. Python 3.11+. Run from a copy. No campaign state."""
import sys,os,json,random,secrets,hashlib,inspect
from pathlib import Path
from dataclasses import asdict
from collections import deque,Counter
base=Path(__file__).resolve().parent
home=Path(os.environ.get('LOCALAPPDATA',''))/'NewPathGM'
root=Path(os.environ['NEW_PATH_ROOT']) if 'NEW_PATH_ROOT' in os.environ else home/'releases'/json.loads((home/'active.json').read_text('utf-8-sig'))['revision']
sys.path.insert(0,str(root))
from scripts import fused_round as f,skill_check as sk
key=base/'seed.txt'
if not key.exists():key.write_text(secrets.token_hex(24))
seed=key.read_text().strip()
# Every actor gets an independent stream per round and action. Never fish for results.
def stream(*keys):
 return random.Random(seed+'|'+repr(keys))
def test(rng,label,level,hy):
 old=sk.roll_d20,sk.roll_3d6
 def three():
  a=[rng.randint(1,6) for _ in range(3)]
  return sum(a),a
 try:
  sk.roll_d20=lambda:rng.randint(1,20)
  sk.roll_3d6=three
  return sk.check_gurps(label,level,apply_auto_results=True) if hy else sk.check_35e(label,15,{10:3,11:4,12:5,14:9,15:10}[level])
 finally:sk.roll_d20,sk.roll_3d6=old
names=['The dead man’s supper','The widow’s two kitchens','The mother’s ground','The furnace spy','Men without coats','An empty coffin','The second lantern','The price of water']
crews=[['Vara','Pell','Dorn'],['Leth','Oda','Bran'],['Senn','Kerr','Moss'],['Harl','Fenn','Bess']]
# HP AC DR Dodge initiative BAB other damage
stats=[(13,14,1,10,3,2,2,6,1),(11,12,0,9,1,1,1,4,1),(18,15,2,9,1,3,2,6,2),(16,14,1,9,2,2,2,6,2),(15,14,1,10,2,2,2,6,1),(18,15,2,9,1,3,2,8,2),(11,12,0,10,1,1,2,6,1),(17,15,1,10,3,3,2,8,2)]
weapons=['cudgel','walking stick','maul','hammer','club','mace','hanger','mace']
work=['catch the answer','seal both plans','lash the turf box','mark the loaded stack','copy the mug drill','pin the cart tongue','seal the second account','lift the wax']
# column 0 = exit, 6,2 work. Blocked terrain, hostile start, deadline, work turns
maps=[
 ([(3,1),(4,3),(6,4)],[(4,2),(7,1)],7,1),
 ([(2,0),(2,1),(2,3),(4,2),(6,0)],[(3,3),(7,3)],7,1),
 ([(3,0),(3,1),(3,2),(5,4)],[(4,3),(7,1)],9,2),
 ([(2,2),(3,2),(4,2),(6,3)],[(4,1),(7,2),(7,4)],5,1),
 ([(2,4),(4,1),(4,3),(6,1)],[(4,2),(7,3),(3,0)],7,2),
 ([(2,1),(2,2),(2,3),(4,0),(4,1)],[(4,3),(7,3),(7,0)],10,2),
 ([(3,1),(3,3),(4,2),(6,4)],[(4,1),(7,2)],7,2),
 ([(2,2),(3,2),(5,0),(5,4)],[(4,3),(7,1)],5,1)]
def cell(p):return chr(65+p[0])+str(p[1]+1)
def dist(p,q):return sum(abs(a-b) for a,b in zip(p,q))
def combat(i,hy,trial,hard=False,roster=None):
 tag=(i,hy,trial,hard)
 block,foes,bell,need=maps[i]
 crew=roster or crews[[0,1,2,3,0,2,1,3][i]]
 leader=crew[0]
 order=crew+['Hook','Nail','Ash'][:len(foes)]
 types=dict(zip(order,[[0,1,2,3,0,2,1,3][i],4,5,7 if hard or i in (3,5) else 6,6,6]))
 pos=dict(zip(order,[(6,2),(5,1),(5,3)]+foes))
 assert len(set(pos.values()))==len(pos) and not set(block)&set(pos.values())
 def sheet(n):
  h,a,d,v,*_=stats[types[n]]
  if hard and n not in crew:h+=2
  return asdict(f.Defender(n,a,d if hy else 0,'Dodge',v,h,max_hp=h))
 hp={n:sheet(n) for n in order}
 init={n:[stream(tag,n,'start').randint(1,20),stats[types[n]][4],stream(tag,n,'tie').getrandbits(32)] for n in order}
 order.sort(key=lambda n:(sum(init[n][:2]),init[n][1],init[n][2]),reverse=True)
 out={};events=[];done=0;result=None;morale=set();routed=set();tick=0
 def log(n,a,**kw):events.append(dict(round=tick,who=n,action=a,**kw))
 def active(n):return n in pos and hp[n]['hp']>0
 def finish(n,stance='Guarded'):
  actor=f.Defender(**hp[n]);skip=actor.begin_own_turn()
  if not skip and hy:actor.declare_stance(stance)
  actor.end_own_turn();hp[n]=asdict(actor)
 def strike(n,t,react=False):
  style='Guarded' if react or not hy else ('Defensive' if n==leader else 'Aggressive' if types[n]==7 else 'Guarded')
  _,_,_,_,_,bab,extra,die,b=stats[types[n]]
  if hard and n not in crew:extra+=1
  off='Arm' in str(hp[n]['crippled'])
  if off:extra-=4;die=4;b=0
  hp[t]['multi_threat_count']=len(engaged[t]-{n})
  engaged[t].add(n)
  rng=stream(tag,tick,n,t,react)
  oldhp=hp[t]['hp']
  if hy:
   data=dict(round_number=tick,location=cell(pos[n]),attacker=dict(name=n,bab=bab,attack_bonus=extra,stance=style,weapon=dict(name='spare stick' if off else weapons[types[n]],dice='1d'+str(die),bonus=b,dmg_type='bludgeoning' if types[n]!=6 else 'slashing')),targets=[hp[t]],seed=rng.getrandbits(63))
   if not react:data['attacker_state']=hp[n]
   rr=f.resolve_round(data);hp[t]=rr['defenders'][t]
   if not react:hp[n]=rr['attacker_state']
   rec=rr['strike_log'][0]
   if (rec.get('crit_table') or {}).get('consequence',{}).get('effect')=='lethal':hp[t]['hp']=-10
  else:
   roll=lambda:rng.randint(1,20)
   hit=lambda x:x==20 or (x!=1 and x+bab+extra>=hp[t]['ac'])
   x=roll();con=roll() if x==20 else None
   dmg=[rng.randint(1,die) for _ in range(2 if con and hit(con) else 1)] if hit(x) else []
   hp[t]['hp']-=sum(dmg)+len(dmg)*b
   if not react:finish(n)
   rec=dict(d20_raw=x,to_hit_mod=bab+extra,target_ac=hp[t]['ac'],confirm_raw=con,dmg_rolls=dmg,dmg_mod=b,damage_dealt=oldhp-hp[t]['hp'])
  log(n,'intercept' if react else 'strike',at=cell(pos[n]),target=t,where=cell(pos[t]),style=style,before=oldhp,after=hp[t]['hp'],roll=rec)
  if hp[t]['hp']<=0:
   out[t]='dead' if hp[t]['hp']<=-10 else 'down'
   del pos[t]
 def route(n,goals):
  q=deque([[pos[n]]]);seen=set(pos.values())|set(block)
  while q:
   path=q.popleft();x,y=path[-1]
   if (x,y) in goals:return path
   for p in ((x-1,y),(x,y-1),(x,y+1),(x+1,y)):
    if p not in seen and 0<=p[0]<8 and 0<=p[1]<5:q.append(path+[p]);seen.add(p)
  return []
 for tick in range(1,bell+1):
  used=set();engaged={n:set() for n in order}
  for n in order:
   if not active(n):continue
   if hp[n]['incapacitated']:
    finish(n);log(n,'turn lost',at=cell(pos[n]));continue
   ours=n in crew
   opponents=[x for x in order if active(x) and (x in crew)!=ours]
   if not ours and not opponents:continue
   if not ours and n not in morale and (hp[n]['hp']*2<=hp[n]['max_hp'] or any(x not in crew and v in ('dead','down') for x,v in out.items())):
    morale.add(n);m=test(stream(tag,n,'nerve'),'nerve',12 if types[n]==7 else 10,hy);log(n,'nerve',roll=m)
    if not m['success']:routed.add(n)
   if n==leader and result==None:
    done+=1;finish(n,'Defensive')
    log(n,work[i],step=done,at=cell(pos[n]))
    if done==need:
     a=test(stream(tag,'work'),work[i],[14,10,14,11,12,14,15,15][i],hy)
     result='full' if a['success'] else 'short' if (a['margin'] if hy else a['total']-15)>=-2 else 'lost'
     log(n,result,roll=a)
    continue
   retreat=n in routed or (ours and (n==leader or not active(leader) or pos[leader][0]<=3 or not opponents or tick>=bell-1))
   near=lambda:[x for x in opponents if active(x) and dist(pos[n],pos[x])==1]
   speed=2 if ('Leg' in str(hp[n]['crippled']) or (n==leader and i in (2,5) and result=='full')) else 4
   if retreat:
    edge=0 if ours else 7
    path=route(n,{(edge,y) for y in range(5)})
    if path:
     start=pos[n];steps=[cell(start)]
     actor=f.Defender(**hp[n]);assert not actor.begin_own_turn()
     if hy:actor.declare_stance('Guarded')
     hp[n]=asdict(actor)
     for dest in path[1:speed+1]:
      if len(steps)>1 or 'Leg' in str(hp[n]['crippled']):
       for x in near():
        if x not in used and not hp[x]['incapacitated'] and x not in routed:
         used.add(x);strike(x,n,True)
         if not active(n) or hp[n]['incapacitated'] or 'Leg' in str(hp[n]['crippled']) and len(steps)>=3:break
      if not active(n) or hp[n]['incapacitated'] or ('Leg' in str(hp[n]['crippled']) and len(steps)>=3):break
      log(n,'limp' if 'Leg' in str(hp[n]['crippled']) else 'withdraw',path=[cell(pos[n]),cell(dest)])
      pos[n]=dest;steps.append(cell(dest))
     actor=f.Defender(**hp[n]);actor.end_own_turn();hp[n]=asdict(actor)
     log(n,'end move',at=cell(pos[n])) if active(n) else None
     if active(n):
      if pos[n][0]==edge:
       out[n]='home' if ours else 'fled';del pos[n];log(n,out[n])
     continue
   if n in routed:
    finish(n);out[n]='yielded';del pos[n];log(n,'yielded');continue
   if n==leader and retreat and not near():
    finish(n,'Defensive');log(n,'exit blocked',at=cell(pos[n]));continue
   if not near() and opponents:
    best=min(opponents,key=lambda x:(x!=leader if not ours else False,dist(pos[x],pos[n])))
    x,y=pos[best];path=route(n,{(x-1,y),(x+1,y),(x,y-1),(x,y+1)})
    if path:
     steps=[cell(pos[n])]
     for dest in path[1:speed+1]:
      pos[n]=dest;steps.append(cell(dest))
      if near():break
     log(n,'close',path=steps)
   if near():strike(n,min(near(),key=lambda x:(x!=leader,hp[x]['hp'])))
   else:finish(n);log(n,'stand',at=cell(pos[n]))
  if not any(active(n) for n in crew):break
 for n in list(pos):
  if n in crew:out[n]='cut off'
 # Deadline is a separation, never a teleport.
 returned=result if (out[leader]=='home') and result else 'lost'
 return dict(job=i+1,system='hybrid' if hy else '3.5',run=trial,hard=hard,crew=crew,init=init,order=order,events=events,states=hp,out=out,rounds=tick,site=result,received=returned,final={n:cell(p) for n,p in pos.items()})
