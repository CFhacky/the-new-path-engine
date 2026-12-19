from wolf import *
rows=[];p=0
def die(n):return dice.roll_die(n)
for w in range(1,157):
 r=dice.check_gurps('Winter watch',18,apply_auto_results=True)
 c=r['critical_success'];fail=r['critical_failure']
 p+= -die(3) if fail else 2 if c or r['margin']>=5 and r['success'] else int(r['success'])
 a=die(20) if w%4==0 and p<50 else 0
 extra=die(8) if fail or 0<a<3 else die(12) if 3<=a<=5 else die(6) if a==20 else 0
 p=min(50,max(0,p+(1 if 10<=a<=14 else 2 if 15<=a<=17 else 0)))
 rows.append([w,r['rolls'],c,fail,a,extra,p])
 if p>=50:break
g=dict(rows=rows,early=die(6),stages=[die(20) for _ in range(4)])
with open('proof/grant.json','x') as f:json.dump(g,f)
print(g)
