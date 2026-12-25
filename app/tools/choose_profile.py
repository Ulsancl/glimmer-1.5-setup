"""Bind this Glimmer build to measured settings, independent of M5/Qwen."""
import sys,json,os,datetime as dt
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from glimmer import *
def ready(name):
 r=read(BASE/'results'/(name+'.json'))
 assert r['complete'] and r['tag']==name
 return r
def select(origin):
 meta=ready(origin)
 p=meta['profile'];assert config(**p)==p and p.get('engine')=='gufo2' and p['quant']=='Q4_U' and p['draft']=='meta' and p.get('w4a8')
 held=ready('final-ab') if p.get('depth')==15 else ready('strict-g2-8-ffn+head+d2+dhead+w32+copy-q')
 assert held['profile']==p
 assert len([r for r in held['rows'] if r['group']=='quiz'])==46
 assert len([r for r in held['rows'] if r['group']=='hard'])==32
 assert len([1 for x in held['rows']if x['group']=='voice' and x['pass']])==6
 assert meta.get('rows')and len(meta['rows'])==7 and all(r['finish']=='stop'and r['visibleLen']>0 for r in meta['rows'])
 assert any(r['name']=='structured'and r['check']for r in meta['rows'])
 mode=ready('base-dflash');precise=mode['profile']
 assert all(precise[k]==v for k,v in dict(depth=15,engine='stock',quant='bf16',ctx=32768,draft='standard').items())
 assert mode['jobs']['coding']['passed']==9
 if p.get('depth')==15:
  jobs=ready('long2-g2-15-ffn+head+d2+dhead+w32+depth+copy-auto-work')
  assert jobs['profile']==p and sum(j['passed'] for j in jobs['jobs'].values())==28 and jobs['preview']['passed']==7
 # Preserve the separately verified maximum context on reselecting the same
 # measured release. Do not change the historical study profiles on disk.
 file=BASE/'config/selected.json'
 prior=read(file)if file.is_file()else {}
 overlay=prior.get('longContext')
 if overlay and prior.get('source')==origin:
  if overlay.get('engine')!=sha(BASE/'native/gufo2-long/runtime/gufo.exe'):raise ValueError('Long-context binary changed')
  if {**prior['profile'],'ctx':p['ctx']}!=p:raise ValueError('Profile drift')
  p=config(**prior['profile'])
  if overlay.get('precisionVerified'):precise=config(**prior['precision'])
 profiles=dict(profile=p,fast=p,precision=precise,api=precise)
 for x in profiles.values():command(x,18263)
 record=dict(**profiles,source=origin,backend='Glimmer 1.5 local OpenUncensored',updated=now(),weights={'Q4_U':read(BASE/'models/Q4_U.json')['sha256'],'meta':read(BASE/'reports/drafter-meta.json')['sha256']})
 if overlay and prior.get('source')==origin:record['longContext']=overlay
 if file.exists():
  existing=read(file)
  if existing.get('backend')!=record['backend']:raise ValueError('Different configuration present')
  save(BASE/'reports'/('selection-'+str(time.time_ns())+'.json'),existing)
 save(file,record)
 assert get_profile('default')==p
 print('chosen',origin,p['engine'],p['depth'],flush=True)
if __name__=='__main__':select(sys.argv[1])
