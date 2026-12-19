"""Isolated New Path GM campaign runner. No writes to live saves or campaign canon."""
import sys, os, json, argparse, hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
HOME=Path(os.environ.get('LOCALAPPDATA',''))/'NewPathGM'
def engine():
 if os.environ.get('NEW_PATH_ROOT'):return Path(os.environ['NEW_PATH_ROOT']).resolve()
 if (HOME/'active.json').is_file():
  v=json.loads((HOME/'active.json').read_text(encoding='utf-8-sig'))['revision']
  if len(v)!=40 or any(i not in '0123456789abcdef' for i in v):raise ValueError('Bad release identifier')
  return HOME/'releases'/v
 for p in HERE.parents:
  if (p/'scripts/gm/gm_planning.py').is_file():return p
 raise SystemExit('Install New Path or set NEW_PATH_ROOT to the checkout that contains scripts/gm/gm_planning.py')
ROOT=engine()
if not (ROOT/'scripts/gm/gm_planning.py').is_file():raise SystemExit('New Path GM release unavailable')
sys.path.insert(0,str(ROOT))
from scripts.gm import gm_planning as gm
from scripts import skill_check as dice
MODEL=json.loads((HERE/'wolf.json').read_text('utf8'))
ORDER=['pits','gate','glass','kiln','barracks','ridge','lamp','spring']
def new(system):
 return dict(system=system,coin=60,king=10000,water=91800,flags=[],dead=0,refugees=0,turns=[])
def facts(s):
 return {k:k in s['flags'] for k in MODEL['facts']}
def preview(s):
 return gm.check_adventure_branch(model=MODEL,completed_scenes=ORDER[:len(s['turns'])],assumptions=facts(s))
def act(s,pick):
 i=len(s['turns'])
 if i>=8 or pick not in ('A','B','C'):raise ValueError('Choose A, B or C during an open watch')
 k=ORDER[i]; plan=preview(s)
 if plan['scenes'][k]['status']!='available':raise ValueError('Unreachable scene')
 A=pick=='A';B=pick=='B';C=pick=='C'
 fee={1:20,2:40,4:20}.get(i,0) if B else 0
 if s['coin']<fee:raise ValueError('Insufficient coin. Choose again.')
 s['coin']-=fee
 flags=s['flags']; events=[]; rolls=[]
 def mark(flag):
  if flag not in flags:flags.append(flag)
 def has(f):return f in flags
 def raw(r):
  rolls.append(r)
  print('Dice',r.get('rolls',r.get('roll_d20',r.get('d12'))),flush=True)
 def field(name,skill,bonus,dc):
  r=dice.check_35e(name,dc,bonus) if s['system']=='35' else dice.check_gurps(name,skill,apply_auto_results=True)
  raw(r);return r['success']
 def work(pool):
  s[pool]-=10000 if B else 5000
  g=s['system']=='gurps'
  r=dice.check_gurps('Union',13 if B else 12,apply_auto_results=True) if g else dice.check_35e('Union',30,26 if B else 24)
  raw(r)
  if not r['success'] or r.get('roll_d20')==1:
   n=dice.roll_die(12);raw({'d12':n});events.append('One mishap VI.4 row '+str(n)+'. Seven days of backlash for this circle.')
   if n==10:
    w=dice.roll_die(4);raw({'rolls':[w],'die':'d4'});events.append('Visitor in '+str(w)+' weeks.')
   mark(pool+'-backlash');return False
  if i==3 and B:
   v=dice.check_gurps('Wolf',12,apply_auto_results=True) if g else dice.check_35e('Wolf',24,9)
   raw(v)
   if (g and v['margin']>=r['margin']) or (not g and v['success']):
    events.append('The wolf resists. No backlash.');return False
   mark('bound')
  return True
 branches=[a for a,b in plan['scenes'].items() if b['status']=='available' and a not in ORDER]
 if i==0:
  if A:mark('tooth' if field('Nel tracks',13,10,19) else 'swallowed')
  elif B:s['coin']+=40;mark('paid');events.append('Bors buries the tooth.')
  else:mark('hound')
 elif i==1:
  if A:mark('path');events.append('Lose the last familiar face. Record whom.')
  elif B:mark('song')
  else:mark('key' if field('Stenn climbs',12,10,20) else 'late')
 elif i==2:
  if A:
   late=has('late') and not has('key')
   mark('mirror' if field('Bel at the wheel',12 if late else 15,11,23 if late else 18) else 'shard')
  elif B:mark('ring');mark('mirror')
  else:mark('workers')
  if has('hound') or has('workers'):mark('allies')
 elif i==3:
  if not C and work('king'):
   mark('joined')
   if A:mark('relief');events.append('Stenn sits until seven.')
  else:mark('loose')
 elif i==4:
  if has('bound') and has('tooth') and s.get('vent',False):
   flags.remove('tooth');flags.remove('bound');mark('yoke-broken')
  npc=gm.npc_decision_brief(actor='Vey',model=MODEL,assumptions=facts(s))
  events.append(npc['recommended']['move'])
  if has('bound'):
   flags.remove('bound');mark('called')
   if has('mirror'):flags.remove('mirror');mark('melted')
   else:mark('baths-lost')
  if A and not has('allies') and not field('Nel, smoke',12,10,20) or C:s['dead']=6
  if C:mark('horse')
  if not s['dead']:
   report=gm.trace_information(model=MODEL,clock='minutes',at=0,fact='flight',witnesses=['Mor'],horizon=120)
   if report['possible_reports'][0]['earliest_possible']==120:mark('report');events.append('Mor’s runner reaches Iven in 120 minutes.')
  events.append(str(12-s['dead'])+' sleepers rescued.')
 elif i==5:
  s['coin']+=200
  if A:
   if not (has('joined') or has('song') or has('tooth') or field('Adro at the stone',12,11,20)):s['refugees']=100
   if has('joined') and not has('relief'):mark('lost-name')
   mark('day')
  elif B:
   if has('shard'):flags.remove('shard');mark('shard-spent')
   elif not has('horse') and not field('Stenn on frame',12,10,20):s['refugees']=200
   mark('frost')
  else:s['refugees']=300;s['coin']+=300;mark('sold-ruby')
  events.append(str(s['refugees'])+' displaced. Sava delivered alive.')
 elif i==6:
  if not C:
   mark('warned')
   if B or not (has('path') or has('report') or field('Adro replies',13,11,19)):mark('breach');events.append('Iven remains at the oil.')
  else:mark('closed')
 elif i==7:
  if not has('warned'):mark('laundry');events.append('Nara and nine others lodged.')
  if has('breach'):events.append('Cover the brass. No name revealed.')
  if not C and work('water'):mark('neme');events.append('Neme carries the first plea.')
  else:events.append('The guild pours by hand.')
 row=dict(watch=k,choice=pick,move=MODEL['scenes'][k]['moves']['ABC'.index(pick)],gates=branches,dice=rolls,events=events,after={x:s[x] for x in ['coin','king','water','dead','refugees']},flags=flags[:],backend=plan['backend'])
 s['turns'].append(row)
 print(k,row['move'],*events,flags,row['after'],flush=True)
 return row

def check(s):
 if s.get('system') not in ['hybrid','35','gurps'] or len(s['turns'])>8:raise ValueError('Bad save')
 if any(type(s[x])!=int or s[x]<0 for x in ('king','water','coin')):raise ValueError('Bad funds')
 if not all(row['watch']==ORDER[j] for j,row in enumerate(s['turns'])):raise ValueError('Bad itinerary')
 if s['turns']:
  row=s['turns'][-1]
  if row['flags']!=s['flags'] or any(s[k]!=v for k,v in row['after'].items()):raise ValueError('Broken snapshot')
def write(s,p):
 check(s)
 with p.open('x',encoding='utf8') as f:json.dump(s,f,ensure_ascii=False,indent=2)
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--load',type=Path);parser.add_argument('--system',choices=['hybrid','35','gurps'],default='hybrid')
 parser.add_argument('--route');parser.add_argument('--vent',action='store_true');parser.add_argument('--out',type=Path)
 a=parser.parse_args()
 s=json.loads(a.load.read_text('utf8')) if a.load else new(a.system)
 check(s)
 if a.vent:s['vent']=True
 output=a.out or Path('wolf-'+os.urandom(4).hex())
 if a.route and (any(c not in 'ABC' for c in a.route) or len(a.route)+len(s['turns'])>8):parser.error('Bad route')
 output.mkdir(parents=True,exist_ok=False)
 print('New Path',ROOT.name,'fresh checkpoints in',output)
 route=iter(a.route) if a.route else None
 while len(s['turns'])<8:
  i=len(s['turns']);k=ORDER[i];sc=MODEL['scenes'][k]
  print(sc['name'],list(zip('ABC',sc['moves'])),s['coin'],'gp',flush=True)
  if route is None:
   chapter=next((HERE.parent.parent/'books').glob(f'{i+1:02}-*.md')).read_text('utf8')
   print(chapter.split('\n# ',1)[0])
   if i==4 and {'bound','tooth'}<=set(s['flags']) and not s.get('vent'):
    s['vent']=input('Break the yoke with the tooth first? Y/N ').upper().startswith('Y')
   ans=input('A/B/C or Q to leave: ').strip().upper()
   if ans=='Q':break
  else:
   ans=next(route,None)
   if ans is None:break
  try:act(s,ans)
  except ValueError as e:
   if route is not None:raise
   print(str(e));continue
  write(s,output/('%02d.json'%(i+1)))
if __name__=='__main__':main()
