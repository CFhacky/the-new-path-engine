import os,sys,json
from pathlib import Path
home=Path(os.environ.get('LOCALAPPDATA',''))/'NewPathGM'
rev=Path(os.environ['NEW_PATH_ROOT']).name if 'NEW_PATH_ROOT' in os.environ else json.loads((home/'active.json').read_text('utf-8-sig'))['revision']
sys.path.insert(0,os.environ.get('NEW_PATH_ROOT',str(home/'releases'/rev)))
from scripts import skill_check as dice
from scripts.gm import gm_table_dispatch as gm
base=Path(__file__).resolve().parent
# Crew, start, outward, site, rate, specialty, road, unknown lead, return danger
jobs=[('Vara',1,1,2,9,14,12,False,False),('Leth',1,1,2,8,10,10,False,False),('Senn',1,4,3,6,14,14,False,True),('Brothers',1,1,2,12,11,11,False,False),('Vara',16,4,2,9,12,12,True,False),('Senn',16,14,56,6,14,14,False,True),('Leth',16,4,2,8,15,10,False,True),('Brothers',16,1,2,12,15,11,False,False)]
def evaluate(m,win):
 return 'full' if win else 'short' if m>=-2 else 'hard'
def play(lane):
 output=[];staff={};fund=1500
 for i,(crew,start,d,w,rate,skill,road,find,hazard) in enumerate(jobs,1):
  assert staff.get(crew,0)<start
  cap=(2*d+w+2*(find+hazard))*rate
  record=[]
  def roll(phase,rating,pen=0):
   b={10:3,11:4,12:5,14:9,15:10}[rating]
   a=dice.check_gurps(phase,rating-pen,apply_auto_results=True) if lane=='hybrid' else dice.check_35e(phase,15+(3 if pen else 0),b)
   m=a['margin'] if lane=='hybrid' else a['total']-a['dc']
   ok=a['success'] if lane=='hybrid' else m>=0
   kind=evaluate(m,ok)
   record.append([phase,kind,a])
   return kind
  lead=roll('find',14) if find else 'known'
  days=d*2+(2 if lead=='short' else 0)+(1 if lead=='hard' else w)
  prize='lead' if lead=='hard' else roll('win',skill)
  homeward=roll('return',road,2) if hazard and prize in ('full','short') else 'safe'
  if homeward=='short': days+=2
  if homeward=='hard':prize='cached '+prize
  end=start+days-1
  cost=rate*days
  assert cost<=cap and fund>=cost
  fund-=cost;staff[crew]=end
  output.append(dict(job=i,crew=crew,start=start,end=end,cap=cap,spent=cost,returned=cap-cost,claim=prize,rolls=record))
 for when in [1,16]:
  assert sum(x['cap'] for x in output if x['start']==when)<=1500-sum(x['spent'] for x in output if x['start']<when)
 return dict(fund=fund,runs=output)
p=base/'dice.json'
if not p.exists():
 p.write_text(json.dumps(dict(rev=rev,hybrid=play('hybrid'),d20=play('d20'),offers=[dice.roll_die(6) for _ in range(3)]),indent=2))
data=json.loads(p.read_text())
for lane in ['hybrid','d20']:
 tape=[die for r in data[lane]['runs'] for _,_,a in r['rolls'] for die in a.get('rolls',[a.get('roll_d20')])]
 def replay(n):
  a=tape.pop(0);assert 1<=a<=n;return a
 with dice.using_dice(replay):assert play(lane)==data[lane] and not tape
 for r in data[lane]['runs']:print(r['job'],r['claim'],r['end'],r['spent'],[a.get('roll_3d6',a.get('roll_d20')) for _,_,a in r['rolls']])
 print(lane,data[lane]['fund'])
print(data['offers'])
ctx=dict(universe='fiction',lane='author',id='Serrat')
def proof(i,crew,end):
 scope=dict(context=ctx,clock='bell',at=1,sources={'ledger':dict(kind='fixture',url='fixture://Serrat/trial',locator=str(i),context=ctx)})
 common=dict(issuer='House',subordinate=crew,starts_at=1,source='ledger')
 allow=dict(action='recover',target='cargo')
 deny=dict(action='pledge',target='house')
 grant=dict(**common,id='g',ends_at=999,allowed=[allow],reserved=[deny])
 task=dict(**common,id='job',deadline=500,objective='Recover evidence',constraints=['No blood price'],required=[dict(**allow,id='a',instruction='Take custody')],discretionary=[dict(**deny,id='b',instruction='Give surety')])
 order=gm.preview_delegated_order(dict(**scope,order=task,grant=grant))
 assert order.get('required') and order['required'][0]['authorized'] and not order['discretionary'][0]['authorized'],order
 request=dict(**scope,viewer='Factor',dispatch=dict(id='letter',sender=crew,recipient='Factor',sealed=True,content='Report '+str(i),source='ledger'),events=[])
 checks=[]
 for j,(kind,actor) in enumerate([('dispatched',crew),('custody',crew),('received','Factor'),('opened','Factor'),('read','Factor')]):
  request['at']=10*end+j
  request['events'].append(dict(id=str(j),kind=kind,actor=actor,at=request['at'],source='ledger',**({'to':'Factor'} if j==1 else {})))
  result=gm.trace_dispatch_delivery(request)
  assert result.get('knowledge',{}).get('read')==(j==4),result
  assert ('content' in result['knowledge'])==(j==4)
  checks.append(result)
 return dict(order=order,checks=checks)
proofs=[proof(str(i),r['crew'],r['end']) for i,r in enumerate(data['hybrid']['runs'],1)]
(base/'dispatch.json').write_text(json.dumps(proofs,indent=2))
print('8 authority checks and 40 delivery cutoffs passed')
# Independent library project starts day 5 with the returned song and the existing watch roll.
p=base/'study.json'
if not p.exists():
 marks=0;study=[]
 while marks<3 and len(study)<4:
  a=dice.check_gurps('History',14,apply_auto_results=True)
  marks=max(0,min(3,marks+(2 if a['critical_success'] or a['margin']>=5 else 1 if a['success'] else -dice.roll_die(3) if a['critical_failure'] else 0)))
  study.append([a,marks])
 p.write_text(json.dumps(study,indent=2))
for a,m in json.loads(p.read_text()):
 print(a['rolls'],a['margin'],m)
 with dice.using_dice((lambda n,seq=iter(a['rolls']):next(seq))):assert dice.check_gurps('History',14,apply_auto_results=True)==a
p=base/'snag.json'
if not p.exists(): p.write_text(str(dice.roll_die(12)))
print('Complication',p.read_text())
assert 596-29*6-20==402 and 100+29-1==128<=135
assert 1500-data['hybrid']['fund']+1000==1920
assert [a[1] for a in json.loads((base/'study.json').read_text())]==[2,3] and json.loads(p.read_text())==7
assert evaluate(-2,False)=='short' and evaluate(-3,False)=='hard' and evaluate(0,True)=='full'
assert data['offers']==[5,1,3]
