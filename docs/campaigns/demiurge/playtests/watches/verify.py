from wolf import *
from contextlib import redirect_stdout
import io
n=0
for path in sorted((HERE/'proof').glob('*/08.json')):
 r=json.loads(path.read_text('utf8'))
 s=new(r['system'])
 with redirect_stdout(io.StringIO()):
  for j,t in enumerate(r['turns']):
   if j==4 and r.get('vent'):s['vent']=True
   draws=[x for d in t['dice'] for x in d.get('rolls',[d.get('roll_d20',d.get('d12'))])]
   def roll(sides):
    v=draws.pop(0)
    assert 1<=v<=sides
    return v
   with dice.using_dice(roll):act(s,t['choice'])
   check(s)
   assert s['turns'][-1]==t and not draws,(path,j)
   n+=1
 assert s==r
 print(path.parent.name,s['system'],''.join(t['choice'] for t in s['turns']),s['coin'],s['dead'],s['refugees'],','.join(s['flags']))
print(n,'replayed turns incl shared openings')
