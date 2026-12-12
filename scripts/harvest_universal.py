"""Corpus-neutral intake for Corpus Mass Translator.
Private source text and checkpoints stay in the explicitly selected output folder.
The original WFB workflow remains available, but is never the default for other books.
"""
import argparse, hashlib, importlib, json, re, sys, tempfile
from pathlib import Path
from collections import Counter
from dataclasses import asdict,is_dataclass
VERSION='2.2.0'
PAGE=re.compile(r'(?m)^#{0,4}\s*\[PDF page (\d+)\]\s*$')
SUFFIXES={'.md','.txt','.pdf','.docx','.epub','.html','.htm'}
RULES=[
 ('D&D 3.5e',r'\bv\.?\s*3\.5\b|3\.5(?:th)? edition|base attack bonus|base atk\s*[+-]'),
 ('D&D 3e',r'\bthird edition\b|\b3\.0 edition\b'),
 ('D&D 5e',r'\bfifth edition\b|\b5th edition\b|\bproficiency bonus\b'),
 ('AD&D 2e',r'\bsecond edition\b|\b2nd edition\b|\bTHAC0\b'),
 ('D&D 4e',r'\bfourth edition\b|\b4th edition\b|\bhealing surges\b'),
 ('GURPS 4e',r'GURPS.{0,35}(?:fourth|4th|4e)'),
 ('GURPS 3e',r'GURPS.{0,35}(?:third|3rd|3e)'),
 ('WFRP',r'warhammer fantasy roleplay'),
 ('WFB',r'\bM\s+WS\s+BS\s+S\s+T\s+W\s+I\s+A\s+Ld\b|warhammer fantasy battles'),
 ('WH40K RPG',r'dark heresy|rogue trader roleplaying|deathwatch roleplaying|wrath and glory|black crusade|only war'),
 ('Pathfinder 2e',r'pathfinder.{0,45}second edition'),
 ('Pathfinder 1e',r'pathfinder roleplaying game'),
]
# Each entry is a named adapter; functions run against SELECTED input only.
ROUTES={
 'D&D 3.5e':[
  ('creature_harvest','index_book','creature_or_npc','path'),
  ('feat_harvest','index_book','feat','path'),
  ('spell_harvest','detect_compendium','spell','lines'),
  ('spell_harvest','detect_roster_titlecase','spell','lines'),
  ('item_harvest','detect_mic','item','lines'),
  ('item_harvest','detect_dmg','item','lines'),
  ('item_harvest','detect_aeg','item','lines'),
  ('power_harvest','detect_xph','psionic_power','lines'),
  ('maneuver_harvest','detect_tob','maneuver','lines'),
  ('mystery_harvest','detect_mysteries','mystery','lines'),
  ('soulmeld_harvest','detect_soulmelds','soulmeld','lines'),
  ('vestige_harvest','detect_vestiges','vestige','lines'),
 ],
 'D&D 5e':[
  ('dnd5e_creature_harvest','detect_5e','creature_or_npc','lines'),
  ('dnd5e_item_harvest','detect_5e_items','item','lines'),
  ('dnd5e_spell_harvest','detect_5e_spells','spell','lines')],
 'AD&D 2e':[
  ('ad2e_spells_harvest','detect_ad2e_spells','spell','lines'),
  ('ad2e_psionics_harvest','detect_ad2e_powers','psionic_power','lines')],
 'GURPS 3e':[
  ('gurps3e_creature_harvest','detect_gurps3e_creatures','creature_or_npc','lines'),
  ('gurps3e_item_harvest','detect_gurps3e_items','item','lines'),
  ('gurps3e_spell_harvest','detect_gurps3e_spells','spell','lines')],
 'GURPS 4e':[
  ('gurps_creature_harvest','detect_gurps_creatures','creature_or_npc','lines'),
  ('gurps_creature_harvest','detect_gurps_inline','creature_or_npc','lines'),
  ('gurps_creature_harvest','detect_gurps_titlecase','creature_or_npc','lines'),
  ('gurps_creature_harvest','detect_gurps_encyclopedia','creature_or_npc','lines'),
  ('gurps_gear_harvest','detect_weapons','weapon','lines'),
  ('gurps_gear_harvest','detect_armor','armour','lines'),
  ('gurps_gear_harvest','detect_concealable_armor','armour','lines'),
  ('gurps_magic_harvest','detect_gurps_magic','spell','lines'),
  ('gurps_trait_harvest','detect_traits','trait','lines'),
  ('gurps_skill_harvest','detect_skills','skill','lines'),
  ('gurps_technique_harvest','detect_techniques','technique','lines')],
 'WFRP':[('wfrp_creature_harvest','detect_wfrp','creature_or_npc','lines'),('wfrp_gear_harvest','detect_owa','item','lines')],
 'WH40K RPG':[( 'wh40krp_adversary_harvest',fn,'creature_or_npc','lines') for fn in ['detect_vertical','detect_profile_row','detect_infamy_row','detect_vertical_inverted','detect_vertical_merged','detect_vertical_bonus']]+[
 ('wh40krp_weapon_harvest','detect_weapons','weapon','lines'),('wh40krp_weapon_harvest','detect_weapons_supp','weapon','lines'),('wh40krp_armour_harvest','detect_armour','armour','lines'),('wh40krp_armour_harvest','detect_armour_supp','armour','lines'),('wh40krp_talent_harvest','detect_dh_table','trait','lines')],
 'D&D 4e':[('dnd4e_portable_adapter','detect','creature_or_npc','lines')],
}
ROUTES['D&D 3e']=ROUTES['D&D 3.5e']
def h(s):return hashlib.sha256(s.encode('utf-8')).hexdigest()
def write_json(p,value):
 tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8');tmp.replace(p)
def read_pages(path):
 ext=path.suffix.lower()
 if ext=='.pdf':
  import fitz
  with fitz.open(path) as doc:
   if not len(doc):raise ValueError('zero-page PDF')
   return [(i,p.get_text()) for i,p in enumerate(doc,1)]
 if ext=='.docx':
  from docx import Document
  d=Document(path)
  return [(1,'\n'.join([p.text for p in d.paragraphs]+[' | '.join(c.text for c in row.cells) for t in d.tables for row in t.rows]))]
 if ext=='.epub':
  import zipfile,xml.etree.ElementTree as ET,posixpath
  from html.parser import HTMLParser
  class Text(HTMLParser):
   def __init__(self):super().__init__();self.parts=[];self.hide=0
   def handle_starttag(self,tag,attrs):
    if tag in ('script','style'):self.hide+=1
    if tag in ('p','div','br','h1','h2','h3','li','tr'):self.parts.append('\n')
   def handle_endtag(self,tag):
    if tag in ('script','style') and self.hide:self.hide-=1
   def handle_data(self,data):
    if not self.hide:self.parts.append(data)
  with zipfile.ZipFile(path) as z:
   root=ET.fromstring(z.read('META-INF/container.xml'));opf=next(x.attrib['full-path'] for x in root.iter() if x.tag.endswith('rootfile'))
   pack=ET.fromstring(z.read(opf));items={x.attrib['id']:x.attrib['href'] for x in pack.iter() if x.tag.endswith('item') and 'href' in x.attrib}
   out=[]
   for i,item in enumerate((x for x in pack.iter() if x.tag.endswith('itemref')),1):
    href=items[item.attrib['idref']];t=Text();t.feed(z.read(posixpath.normpath(posixpath.join(posixpath.dirname(opf),href))).decode('utf-8',errors='replace'));out.append((i,''.join(t.parts)))
   return out
 raw=path.read_text(encoding='utf-8-sig')
 if ext in {'.html','.htm'}:
  from html.parser import HTMLParser
  class P(HTMLParser):
   def __init__(self):super().__init__();self.parts=[]
   def handle_data(self,s):self.parts.append(s)
  p=P();p.feed(raw);raw='\n'.join(p.parts)
 parts=PAGE.split(raw)
 if len(parts)>1:return [(int(parts[i]),parts[i+1].strip()) for i in range(1,len(parts),2)]
 return [(i,t) for i,t in enumerate(raw.split('\f'),1)]
def late35(lines,pm):
 pat=re.compile(r'^\s*([A-Za-z][^\n]{1,85}?)\s+CR\s+(\d+(?:/\d+)?)\s*(?:[|*]\s*)?$',re.I)
 found=[(i,m) for i,s in enumerate(lines) if (m:=pat.match(s))]
 for j,(i,m) in enumerate(found):
  end=min(found[j+1][0] if j+1<len(found) else len(lines),i+110)
  b='\n'.join(lines[i:end]);score=sum(bool(re.search(rx,b,re.I|re.M)) for rx in [r'\bInit\s*[+-]',r'\bAC\s+\d+',r'\bhp\s+\d+',r'\bFort\s*[+-]',r'\b(?:Melee|Ranged)\s',r'\bAbilities\s+Str'])
  if score>=4:yield dict(name=m[1].strip(),cr=m[2],start=i,end=end,page=pm[i],field_signals=score)
def main(argv=None):
 a=argparse.ArgumentParser(description=__doc__)
 a.add_argument('inputs',nargs='*',type=Path)
 a.add_argument('--output',required=True,type=Path)
 a.add_argument('--engine',type=Path,default=Path(r'I:\repos\New-Path_Engine\repo'))
 a.add_argument('--manifest',type=Path);a.add_argument('--match',help='case-insensitive regex on manifest keys')
 a.add_argument('--edition',help='explicit system for all selected sources')
 a.add_argument('--system',action='append',default=[],help='filename=edition overrides')
 a.add_argument('--adapter',action='append',default=[],help='extra module:function:category (lines,pages,book interface)')
 a.add_argument('--semantic-only',action='store_true')
 a.add_argument('--refresh',action='store_true',help='rebuild source candidates, not conversion worklists')
 a.add_argument('--strict',action='store_true',help='nonzero exit if source/adapter error')
 args=a.parse_args(argv)
 if not args.inputs and not(args.manifest and args.match):a.error('explicit inputs or --manifest plus --match required; no global Warhammer default')
 if args.manifest and not args.match:a.error('--manifest requires --match to prevent accidental corpus-wide scans')
 override=dict(x.split('=',1) for x in args.system)
 sys.path.insert(0,str(args.engine/'scripts'))
 out=args.output;out.mkdir(parents=True,exist_ok=True)
 # Independent intake checkpoint; never overwrite the legacy translation state or a reviewed registry.
 statefile=out/'intake_state.json'; regfile=out/'intake_candidates.json'
 if statefile.exists() and not args.refresh:
  state=json.loads(statefile.read_text(encoding='utf-8'));registry=json.loads(regfile.read_text(encoding='utf-8'))
  if state.get('version')!=VERSION:raise SystemExit('version mismatch; use new output folder or --refresh after preserving review records')
 else:state={'version':VERSION,'sources':{}};registry=[]
 chosen={};missing=[]
 for p in args.inputs:
  if not p.exists():missing.append(str(p));continue
  for q in p.rglob('*') if p.is_dir() else [p]:
   if q.is_file() and q.suffix.lower() in SUFFIXES:chosen[str(q.resolve())]=q.resolve()
   elif q==p and q.is_file():missing.append(str(q)+' (unsupported format)')
 if args.manifest:
  manifest=json.loads(args.manifest.read_text(encoding='utf-8-sig'))
  for key,rec in manifest.items():
   if not re.search(args.match,key,re.I):continue
   pdf=args.manifest.parent/key
   if rec.get('ocr_status')=='done':
    p=Path(rec.get('ocr_output_md') or '')
    if not p.is_absolute():p=args.manifest.parent/p
    if not p.is_file():missing.append(key+' (OCR marked done but extraction missing)');continue
   elif rec.get('ocr_status')=='skipped_has_text':
    p=Path(rec.get('text_output_md') or str(pdf))
    if not p.is_absolute():p=args.manifest.parent/p
    if not p.is_file():p=pdf
   else:missing.append(key+' (OCR status '+str(rec.get('ocr_status'))+')');continue
   if p.is_file():chosen[str(p.resolve())]=p.resolve()
   else:missing.append(str(p))
 for path in sorted(chosen.values()):
  key=str(path); sha=hashlib.sha256(path.read_bytes()).hexdigest()
  sig=h(json.dumps([sha,args.edition,override,args.adapter,args.semantic_only,VERSION],sort_keys=True))
  if state['sources'].get(key,{}).get('signature')==sig and state['sources'][key].get('status')=='harvested':continue
  source=[];report={'path':key,'source_sha256':sha,'signature':sig,'status':'error','adapter_results':[],'gaps':[]}
  try:
   pp=read_pages(path);header='\n'.join(t for _,t in pp[:12])
   signals=[name for name,rx in RULES if re.search(rx,header,re.I)]
   edition=override.get(path.name) or args.edition or (signals[0] if len(signals)==1 else 'unresolved')
   report.update(edition=edition,edition_signals=signals,pages=len(pp))
   if edition=='unresolved':report['gaps'].append('Edition unresolved; semantic review retained; no guessed mechanical conversion.')
   lines=[];pm=[];local=[];seen=set()
   def add(category,name,start,end,block,route,adapter,fields=None,page=None,localstart=None,localend=None):
    p=page if page is not None else (pm[start] if 0<=start<len(pm) else None)
    rid=h(f'{sha}|{p}|{start}|{end}|{category}|{name.casefold()}')[:24]
    if rid in seen:return
    seen.add(rid)
    source.append(dict(candidate_id=rid,source_book=path.name,source_path=key,source_sha256=sha,source_page=p,line_start=localstart if localstart is not None else (local[start] if start<len(local) else None),line_end=localend if localend is not None else (local[end-1] if 0<end<=len(local) else None),source_end_page=pm[end-1] if 0<end<=len(pm) else p,category=category,name=name,source_system=edition,verbatim_block=block,block_sha256=h(block),route=route,adapter=adapter,parsed_fields=fields or {},status='harvested_pending_review',tier=None,relevance=None))
   for p,t in pp:
    start=len(lines);ls=t.splitlines()
    lines.append(f'## [PDF page {p}]');pm.append(p);local.append(0)
    lines.extend(ls);pm.extend([p]*len(ls));local.extend(range(1,len(ls)+1))
    if t.strip() and '[OCR ERROR' not in t:
     add('semantic_review',f'Page/section {p}',start+1,len(lines),t,'semantic_read','complete_page',page=p,localstart=1,localend=len(ls))
    else:report['gaps'].append(f'Page/section {p}: empty or OCR error; inspect source')
   report['readable']=len(source)
   if not args.semantic_only:
    routes=ROUTES.get(edition,[])+[tuple(x.split(':'))+('lines',) for x in args.adapter]
    if not routes and edition!='unresolved':report['gaps'].append('No selected deterministic adapter; semantic candidates retained. WFB legacy specialized sweep remains separately available.')
    with tempfile.TemporaryDirectory() as td:
     f=Path(td)/'source.md';f.write_text('\n'.join(lines),encoding='utf-8')
     for mod,fn,cat,mode in routes:
      receipt={'adapter':mod+':'+fn,'category':cat,'count':0}
      try:
       func=getattr(importlib.import_module(mod),fn)
       if mode=='path':ls,items=func(f)
       elif mode=='lines4':ls,items=lines,func(lines,path.stem)
       else:ls,items=lines,func(lines,pm,path.stem)
       for item in items:
        d=asdict(item) if is_dataclass(item) else dict(item)
        name=str(d.get('name','')).strip();start=d.get('start');end=d.get('end')
        if not name or not isinstance(start,int) or not isinstance(end,int) or not 0<=start<end<=len(ls):
         receipt['unlocated']=receipt.get('unlocated',0)+1;continue
        # Do not guess location if a specialized adapter changed the input line sequence.
        if ls!=lines and (len(ls)!=len(lines) or ls[start:end]!=lines[start:end]):
         receipt['unlocated']=receipt.get('unlocated',0)+1;continue
        n=len(source);add(cat,name,start,end,'\n'.join(ls[start:end]),'system_translator',receipt['adapter'],fields=d);receipt['count']+=len(source)-n
       receipt['status']='ok'
      except Exception as e:receipt.update(status='error',error=f'{type(e).__name__}: {e}')
      report['adapter_results'].append(receipt)
    if edition=='D&D 3.5e':
     n=len(source)
     for d in late35(lines,pm):add('creature_or_npc',d['name'],d['start'],d['end'],'\n'.join(lines[d['start']:d['end']]),'system_translator','late35_header',fields=d)
     report['adapter_results'].append({'adapter':'late35_header','category':'creature_or_npc','count':len(source)-n,'status':'ok'})
   report['mechanical_candidates']=len(source)-report['readable'];report['semantic_state']='pending_interpretation'
   report['status']='harvested' if report['readable'] else 'error'
  except Exception as e:report['error']=f'{type(e).__name__}: {e}'
  registry=[r for r in registry if r['source_path']!=key]+source
  state['sources'][key]=report
  write_json(regfile,registry);write_json(statefile,state)
  print(path.name,report['status'],'semantic',report.get('readable',0),'mechanical',report.get('mechanical_candidates',0),flush=True)
 state['missing_inputs']=missing;write_json(statefile,state);write_json(regfile,registry)
 report={'version':VERSION,'sources':list(state['sources'].values()),'missing_inputs':missing,'categories':dict(Counter(r['category'] for r in registry)),'triage_required':True,'conversion_complete':False}
 write_json(out/'intake_coverage.json',report)
 print(json.dumps({'sources':len(state['sources']),'missing':len(missing),'candidates':len(registry),'categories':report['categories']},ensure_ascii=False))
 errors=missing or any(s['status']=='error' or any(a['status']=='error' for a in s['adapter_results']) for s in state['sources'].values())
 return int(bool(errors)) if args.strict else 0
if __name__=='__main__':sys.exit(main())
