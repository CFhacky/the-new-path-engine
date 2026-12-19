from road import *
import itertools
def audit(a):
 i=a['job']-1;walls,spawns,bell,need=maps[i];team=a['crew']
 assert team[0].split('-')[0]==['Vara','Leth','Senn','Harl','Vara','Senn','Leth','Harl'][i]
 pos=dict(zip(team+['Hook','Nail','Ash'],[(6,2),(5,1),(5,3)]+spawns))
 vals={x:y['max_hp'] for x,y in a['states'].items()}
 seen=set();workdone=0
 for e in a['events']:
  n=e['who'];assert n in pos and vals[n]>0
  if 'at' in e:assert cell(pos[n])==e['at']
  if 'path' in e:
   assert cell(pos[n])==e['path'][0] and len(e['path'])<=5
   for c in e['path'][1:]:
    dest=(ord(c[0])-65,int(c[1:])-1)
    assert dist(pos[n],dest)==1 and dest not in pos.values() and dest not in walls
    pos[n]=dest
  if 'after' in e:
   t=e['target'];assert t in pos and (t in team)!=(n in team)
   assert cell(pos[t])==e['where'] and vals[t]==e['before']
   assert dist(pos[n],pos[t])==1
   k=(e['round'],n,e['action']);assert k not in seen;seen.add(k)
   vals[t]=e['after']
   if vals[t]<=0:del pos[t]
  if e['action'] in ('home','fled','yielded'):
   if e['action']!='yielded':assert pos[n][0]==(0 if n in team else 7)
   del pos[n]
  if 'step' in e:workdone+=1;assert n==team[0] and pos[n]==(6,2)
 assert a['rounds']<=bell
 if a['received']!='lost':assert workdone==need and a['out'][team[0]]=='home'
 assert all(vals[n]==v['hp'] for n,v in a['states'].items())
 assert {x:cell(p) for x,p in pos.items()}==a['final']
def summary(a):
 return dict(rounds=a['rounds'],blows=sum('after' in e for e in a['events']),intercepts=sum(e['action']=='intercept' for e in a['events']),full=int(a['received']=='full'),short=int(a['received']=='short'),lost=int(a['received']=='lost'),stranded=sum(a['out'][n]!='home' for n in a['crew']),deaths=sum(a['out'][n]=='dead' for n in a['crew']),critical=sum(bool(e.get('roll',{}).get('crit_table')) for e in a['events']))
def save(file,a):
 (base/(file+'.json')).write_text(json.dumps(a,ensure_ascii=False,indent=1),encoding='utf8')
def campaigns(hy,pressure):
 # If a field worker misses the second sailing, use a named local relief at the same daily rate.
 available={};runs=[];fund=1500
 for i in range(8):
  ci=[0,1,2,3,0,2,1,3][i];company=crews[ci];start=1 if i<4 else 16
  party=[n if available.get(n,0)<=start else n+'-relief' for n in company]
  days=[4,4,11,4,10,84,10,4][i];rate=[9,8,6,12][ci]
  rolls=[];fight=None;delay=0
  def roll(label,lev):
   x=test(stream('route',i,hy,label),label,lev,hy);rolls.append(x);return x
  def grade(x):
   return 'full' if x['success'] else 'short' if (x['margin'] if hy else x['total']-15)>=-2 else 'lost'
  find=grade(roll('three inns',14)) if i==4 and not pressure else 'full'
  if find=='lost':result='lost';days=9
  else:
   if find=='short':delay=2
   if pressure or not roll('avoid contact',[12,10,14,11,12,14,10,11][i])['success']:
    fight=combat(i,hy,0,roster=party);audit(fight);result=fight['received']
   else:result=grade(roll(work[i],[14,10,14,11,12,14,15,15][i]))
  end=start+days+delay-1
  medical={}
  if fight:
   for n in party:
    state=fight['states'][n];status=fight['out'][n]
    if status=='home':
     available[n]=end+1+state['max_hp']-state['hp'] if not state['crippled'] else 9999
    else:
     available[n]=9999
     if status=='down':
      hp=state['hp'];checks=[]
      while -10<hp<0:
       v=stream('bleed',i,hy,n,hp).randint(1,100);checks.append(v)
       if v<=10:break
       hp-=1
      medical[n]=[checks,hp,'dead' if hp<=-10 else 'stable on site']
     else:medical[n]=[[],state['hp'],status]
   for n,status in fight['out'].items():
    if n in party or status!='down':continue
    hp=fight['states'][n]['hp'];checks=[]
    while -10<hp<0:
     v=stream('bleed',i,hy,n,hp).randint(1,100);checks.append(v)
     if v<=10:break
     hp-=1
    medical[n]=[checks,hp,'dead' if hp<=-10 else 'stable on site']
  cost=rate*(days+delay);fund-=cost;assert fund>=0
  runs.append(dict(job=i+1,crew=party,start=start,end=end,cost=cost,remaining=fund,rolls=rolls,fight=fight,receipt=result,medical=medical,ready=available.copy()))
 return runs
if __name__=='__main__':
 runs={h+' '+m:campaigns(h=='hybrid',m=='contact') for h in ['hybrid','3.5'] for m in ['contact','open']}
 save('journeys',runs)
 for k,v in runs.items():print(k,[(a['receipt'],bool(a['fight']),a['medical']) for a in v])
 statsout=[]
 for h,hard,i in itertools.product([True,False],[False,True],range(8)):
  c=Counter();digest=hashlib.sha256()
  for j in range(1,101):
   a=combat(i,h,j,hard);audit(a);c.update(summary(a));digest.update(json.dumps(a,sort_keys=True).encode())
  statsout.append(dict(system=a['system'],hard=hard,job=i+1,**c,digest=digest.hexdigest()))
 save('stress',statsout)
 print('3200 runs verified')
