from fire import *
def run():
 assert low['packets']==2 and high['packets']==5 and polar['max_range']==60
 save('profiles.json',rules)
 # Explicit edge conditions with supplied dice, separate from played samples
 class Seq:
  def __init__(self,*v):self.it=iter(v)
  def randint(self,a,b):
   n=next(self.it);assert a<=n<=b;return n
 for i in range(5):
  for x in [False,True]:
   t=body(i);cnt=6*(i+1)+3*x
   assert ray(Seq(20,20,*([1]*cnt)),i,t,x)['damage']==cnt
   assert ray(Seq(1),i,t,x)['damage']==0
  q=body(i);q['fire']=5
  assert flare(Seq(*([3]*(4*(i+1))),20),i,[('q',q,20,True),('hidden',body(i),10,False),('far',body(i),25,True)])['hits']=={'q':{'reflex':20,'passed':True,'damage':6*(i+1)-5,'hp':HP[i]-6*(i+1)+5}}
 assert missile(Seq(9),high,25)['damage']==0 and missile(Seq(10,1,1,1,1,1),high,25)['damage']==10
 assert missile(Seq(),high,shield=True)['damage']==0
 z=body(4);wound(Seq(1),z,{'damage':50});assert z['hp']==-10
 assert cast(Seq(9),'Polar',body(2))['damage']==0
 assert cast(Seq(10,1),'Polar',body(2))['damage']==0
 schedules={};matrix=[];lanes=[];rescues=[]
 for i in range(8):
  schedules[str(i+1)]=[way(i,0,b) for b in [False,True]]
  count=[0,0];harms=[0,0];loss=0
  for j in range(1,201):
   pair=[way(i,j,b) for b in [False,True]]
   for b,v in enumerate(pair):
    assert v['safe']==(v['position']>=40 and v['hp']>0)
    assert v['hp']==v['initial']-sum(e[4]['damage'] for e in v['events'] if len(e)==6)
    if b:assert not any(e[1]=='Mage' and len(e)==6 for e in v['events'] if e[0]>1)
    count[b]+=v['safe'];harms[b]+=v['initial']-v['hp']
   loss+=pair[0]['safe'] and not pair[1]['safe']
  lanes.append([i+1,*count,*harms,loss])
 for b in [False,True]:
  schedules['press'+str(b)]=press(0,b)
  res=[press(j,b) for j in range(1,201)]
  for v in res:
   assert v['daybreak']==(b and any(e[1]=='Ilen' for e in v['events']))
   if b and not v['daybreak']:assert v['state']['Ilen']['hp']<=0
   if v['safe']:assert v['state']['Widow']['hp']>0 and v['state']['Boy']['hp']>0
  rescues.append([b,sum(x['safe'] for x in res),sum(x['state']['Ilen']['hp']>0 for x in res),sum(x['state']['Boy']['hp']<=0 for x in res),sum(x['state']['Widow']['hp']<=0 for x in res)])
 for c in [False,True]:
  for a in range(5):
   for b in range(5):
    if a==b:schedules[tiers[a]+str(c)]=duel(a,b,0,c)
    outcomes=collections.Counter()
    for j in range(1,101):
     z=duel(a,b,j,c);outcomes[z['winner']]+=1
     for r,n,v in z['events']:
      if 'dice' in v:
       factor=1+v.get('critical',False)
       assert len(v['dice'])==(a+1 if n=='Enhanced fire ray' else b+1)*(1 if c else 3)*factor+(3 if n=='Enhanced fire ray' and not c else 0)
    matrix.append([c,a,b,outcomes['Enhanced fire ray'],outcomes['Reinforced armour'],outcomes['bell']])
 for i in (0,2,4,6):
  schedules['breach'+str(i+1)]=[way(i,0,b,True) for b in [False,True]]
  lanes.append([str(i+1)+' breach',*[sum(way(i,j,b,True)['safe'] for j in range(1,201)) for b in (False,True)],None,None,None])
 schedules['failed63']=press(63);schedules['failed197']=press(197)
 save('plays.json',schedules);save('counts.json',dict(lanes=lanes,press=rescues,duels=matrix))
 print(lanes,rescues,[v for v in matrix if v[1]==v[2]])
if __name__=='__main__':run()
