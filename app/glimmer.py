"""Local OpenUncensored Glimmer runner. No external services or shell tools."""
import argparse,contextlib,hashlib,http.client,json,os,pathlib,re,secrets,socket,subprocess,sys,time
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE))
from runtime_check import profile_issues, rock, runtime_home
ROOT=BASE.parent
REF=ROOT/'Glimmer-Qwen4-벤치마크'
STOCK=REF/'engine'
BF=REF/'glimmer-bf16.gguf'
DRAFT=REF/'dflash-test'/'dflash-Muse-Glimmer-1.5-30B-Q4_0.gguf'
DRAFT_K=BASE/'models/dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf'
DRAFT_META=BASE/'models/dflash-Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf'
MODEL='local-glimmer'
PROFILES={'bf16':BF,**{n:BASE/'models'/('Glimmer-OpenUncensored-'+n+'.gguf') for n in ('Q4_K_M','Q5_K_M','Q6_K','Q4_U','Q4_H')}}
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
def save(f,obj):
 f=Path(f)
 tmp=f.with_name(f.name+'.tmp-'+secrets.token_hex(5))
 tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
 os.replace(tmp,f)
def sha(f):
 with Path(f).open('rb')as s:return hashlib.file_digest(s,'sha256').hexdigest()
def now():return time.strftime('%Y-%m-%d %H:%M:%S')
def check(path):
 if not path.is_file() or path.is_symlink() or path.stat().st_size<1:raise RuntimeError('Expected local file: '+str(path))
 return path
def exclusive():
 # Refuse to start over another active or idle M5 instance. Only use the OS
 # process list and a local port test, never stop another service here.
 names=subprocess.check_output(['tasklist.exe','/FO','CSV','/NH'],creationflags=subprocess.CREATE_NO_WINDOW).lower()
 for n in [b'"gufo-turbo.exe"',b'"gufo.exe"',b'"gufo-plus.exe"',b'"llama-server.exe"',b'"llama-quantize.exe"']:
  if n in names:raise RuntimeError('다른 모델 서버가 실행 중입니다. 해당 서버를 유지하고 Glimmer 실행을 보류했습니다.')
 with socket.socket()as s:
  s.settimeout(1)
  if s.connect_ex(('127.0.0.1',18284))==0:raise RuntimeError('M5 제어센터가 동작 중입니다.')
def bindport():
 with socket.socket()as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def config(quant='bf16',depth=15,engine='stock',ctx=32768,gate=0.,ram=1024,alias=MODEL,kv='f16',draft='standard',fused=False,w4a8=False,accelerators='',precision='both'):
 if type(ctx) is not int or quant not in PROFILES or engine not in ('stock','adaptive','hip','gufo','gufo2','gufo3','franz') or draft not in ('standard','K','meta') or alias!=MODEL or not 0<=depth<=15 or not 0<=gate<=1 or not 2048<=ctx<=1048576 or not 0<=ram<=8192 or kv not in ('f16','q8_0'):raise ValueError('Unsupported profile')
 if precision not in ('embed','head','both')or (precision!='both'and engine!='gufo3'):raise ValueError('Invalid precision mode')
 if (engine=='gufo3')!=(quant=='Q4_H'):raise ValueError('The hybrid file is only used by the hybrid engine')
 if not isinstance(w4a8,bool)or(w4a8 and (engine not in ('gufo','gufo2','gufo3')or quant not in ('Q4_U','Q4_H'))):raise ValueError('W4A8 needs a compatible GGUF')
 if not isinstance(fused,bool)or(fused and engine!='gufo'):raise ValueError('Only the HIP engine supports fused normalization')
 if accelerators:
  if engine not in ('gufo2','gufo3')or not w4a8 or not isinstance(accelerators,str)or not set(accelerators.split('+'))<={'ffn','head','dhead','d1','d2','w8','w16','w32','depth','copy','trace'}:raise ValueError('Unknown target option')
  if len([n for n in accelerators.split('+')if n.startswith('w')])>1 or 'd1'in accelerators and 'd2'in accelerators:raise ValueError('Conflicting kernel options')
 return dict(quant=quant,depth=depth,engine=engine,ctx=ctx,gate=gate,ram=ram,alias=alias,kv=kv,draft=draft,**({'fused':True} if fused else {}),**({'w4a8':True} if w4a8 else {}),**({'accelerators':accelerators} if accelerators else {}),**({'precision':precision}if engine=='gufo3'else {}))
def command(profile,port):
 cfg=config(**profile)
 d=cfg['depth']
 home=runtime_home(BASE,STOCK,cfg)
 device='ROCm0'if cfg['engine']=='hip' else 'Vulkan0'
 # Keep the measured 32K engine untouched. Only the full-length, verified
 # Glimmer 1.5 target and its matching draft use the new memory layout.
 long_gguf=cfg['engine']=='gufo2' and cfg['ctx']>32768
 if long_gguf:
  if cfg['ctx']%64 or cfg['quant']!='Q4_U' or not cfg.get('w4a8') or cfg['kv']!='f16' or (d and cfg['draft']!='meta'):raise ValueError('Unsupported long-context Glimmer configuration')
 issues=installation_issues(cfg)
 if issues:raise RuntimeError('Glimmer 실행 준비가 필요합니다. '+' / '.join(issues))
 exe=check(home/('gufo.exe'if cfg['engine'] in ('gufo','gufo2','gufo3','franz')else 'llama-server.exe'))
 weights=check(PROFILES[cfg['quant']])
 if weights==BF and weights.stat().st_size!=55725521600:raise RuntimeError('Unexpected BF16 size')
 if weights!=BF:
  rec=read(BASE/'models'/(cfg['quant']+'.json'))
  if not rec.get('valid') or rec['size']!=weights.stat().st_size or rec['mtime']!=weights.stat().st_mtime_ns:raise RuntimeError('Model file changed')
 if cfg['engine']=='gufo3'and cfg['precision']!='both':
  extra=check(PROFILES['Q4_U']);pin=read(BASE/'models/Q4_U.json')
  if not pin.get('valid')or pin['size']!=extra.stat().st_size or pin['mtime']!=extra.stat().st_mtime_ns:raise ValueError('Missing verified companion')
 if home!=STOCK:
  pins=read(home/'verified.json')
  for name,digest in pins.items():
   if Path(name).name!=name or sha(check(home/name))!=digest:raise RuntimeError('Engine identity changed')
 draft={'K':DRAFT_K,'meta':DRAFT_META,'standard':DRAFT}[cfg['draft']]
 if d:
  check(draft)
  if draft.stat().st_size!=(1883987232 if draft==DRAFT_K else 1883980192 if draft==DRAFT_META else 1573620736):raise RuntimeError('Unexpected drafter')
 if cfg['engine']=='franz':
  if d not in (0,15) or cfg['gate'] or weights==BF:raise ValueError('Franz GGUF engine uses its own adaptive width')
  options=[str(exe),'serve','--host','127.0.0.1','--port',str(port),'llm','--model',str(weights.relative_to(BASE)),'--served-model-name',MODEL,'--context',str(cfg['ctx']),'--sessions','1','--think','on','--reasoning-effort','low','--max-tokens','-1','--cache-ram-bytes',str(cfg['ram']*1024**2) if cfg['ram'] else 'off','--speculative','dflash2'if d else 'off']
  if d:options+=['--dflash-model',str(draft.relative_to(BASE))]
  return BASE,options
 if cfg['engine'] in ('gufo','gufo2','gufo3'):
  if (cfg['ctx']>32768 and not long_gguf) or weights==BF:raise ValueError('Gufo GGUF profile only')
  options=[str(exe),'serve','--host','127.0.0.1','--port',str(port),'llm','--model',str(weights.relative_to(BASE)),'--served-model-name',MODEL,'--context',str(cfg['ctx']),'--sessions','1','--think','on','--reasoning-effort','low','--max-tokens','-1','--muse-ctx',str(cfg['ctx']),'--muse-draft-max',str(d),'--muse-tokenizer','native/gufo','--cache-ram-bytes',str(cfg['ram']*1024**2)if cfg['ram']else'off']
  if d:
   if draft not in (DRAFT_K,DRAFT_META):raise ValueError('Q4_K DFlash2 required for Gufo')
   options.extend(['--muse-dflash',str(draft.relative_to(BASE))])
   if cfg['gate']>0:options+=['--muse-draft-adaptive']
  if cfg.get('w4a8'):options+=['--muse-w4a8']
  return BASE,options
 options=[str(exe),'-m',str(weights),'--offline','--host','127.0.0.1','--port',str(port),'--alias',MODEL,'--device',device,'-ngl','999','-fa','on','-np','1','-c',str(cfg['ctx']),'--jinja','--no-ui','--fit','off','--cache-ram',str(cfg['ram']),'--reasoning-format','auto','--temp','0','--cors-origins','localhost','--cache-prompt' if cfg['ram'] else '--no-cache-prompt']
 if d:
  options+=['--model-draft',str(draft),'--spec-type','draft-dflash2','--spec-draft-n-max',str(d),'--spec-draft-p-min',str(cfg['gate']),'-ngld','999','--device-draft',device]
 if cfg['kv']!='f16':options+=['-ctk',cfg['kv'],'-ctv',cfg['kv']]
 return home,options
def get_profile(name):
 if name=='bf16':name='precision'
 if name=='Q4_H':return config('Q4_H',engine='gufo3',draft='meta',w4a8=True)
 if name in ('default','fast','precision','api'):
  f=BASE/'config'/'selected.json'
  if not f.exists():return config()
  profiles=read(f);key='profile' if name=='default' else name
  if key not in profiles:raise ValueError('프로필이 준비되지 않았습니다.')
  return config(**profiles[key])
 return config(name)
def installation_issues(cfg,portable=False):
 return profile_issues(cfg,BASE,STOCK,PROFILES,{'K':DRAFT_K,'meta':DRAFT_META,'standard':DRAFT},portable=portable)
def check_profiles():
 usable=[]
 for name in ('default','fast','precision','api','Q4_H'):
  try:
   cfg=get_profile(name)
   issues=installation_issues(cfg,portable=True)
   if not issues:command(cfg,18263)
  except (ValueError,OSError,RuntimeError,KeyError,TypeError)as e:
   issues=[str(e)]
  if not issues:usable.append(name)
  print(name,' · ',' / '.join(issues) if issues else '파일 점검 통과')
 print('파일 점검을 통과한 프로필 · '+(', '.join(usable) or '없음'))
 return usable
class _PrefillStatus:
 """Read positions only from this child process, never the submitted text."""
 pattern=re.compile(rb'\[Glimmer-long\] positions=(\d+) total=(\d+) reused=(\d+)')
 def __init__(self,log):
  self.log=log;self.offset=None;self.event=None
  if log is not None:
   try:self.offset=log.stat().st_size
   except OSError:pass
 def start(self):
  if self.offset is None:return
  import threading
  self.event=threading.Event()
  def watch():
   try:
    with self.log.open('rb')as fd:
     fd.seek(self.offset)
     carry=b''
     while not self.event.wait(1.0):
      chunk=carry+fd.read(262144)
      lines,_,carry=chunk.rpartition(b'\n')
      carry=carry[-256:]
      events=self.pattern.findall(lines)
      if events:
       done,total,reused=map(int,events[-1])
       if done==total:return
       if not self.event.is_set()and 0<done<total:
        print(f'\r입력 처리 {done:,} / {total:,} · {100*done/total:.1f}% · 재사용 {reused:,}',end='',flush=True)
   except (OSError,ValueError):pass
  self.worker=threading.Thread(target=watch,daemon=True)
  self.worker.start()
 def stop(self):
  if self.event:
   self.event.set();self.worker.join(timeout=1);self.event=None
   print('\r'+' '*70+'\rGlimmer > ',end='',flush=True)
 def reused(self,prompt):
  if self.offset is None:return None
  try:
   with self.log.open('rb')as f:
    f.seek(self.offset)
    z=re.findall(rb'muse_glimmer: prefill prompt_tokens=(\d+) reused=(\d+) appended=(\d+)',f.read(1048576))
    if len(z)==1:
     total,repeat,added=map(int,z[0])
     if total==prompt and total==repeat+added:return repeat
  except (ValueError,OSError):pass
  return None
class Local:
 def __init__(self,port,key,profile):self.port=port;self.key=key;self.profile=profile
 def http(self,route,body=None,timeout=8):
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=timeout)
  try:
   c.request('POST' if body is not None else 'GET',route,body=None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.key})
   r=c.getresponse()
   if r.status!=200:
    msg=r.read(600).decode('utf8','replace')
    raise RuntimeError((r.status,msg[:300]))
   return json.loads(r.read().decode('utf8','replace'))
  finally:c.close()
 def ask(self,messages,effort='low',cache=True,limit=None,tools=None,temp=0.,seed=5501,show=False):
  body=dict(messages=messages,model=MODEL,stream=True,stream_options=dict(include_usage=True),temperature=temp,top_k=1 if temp==0 else 64,top_p=1 if temp==0 else .95,min_p=0,seed=seed,cache_prompt=cache,reasoning_effort=effort,chat_template_kwargs={'reasoning_effort':effort})
  if self.profile['engine'] in ('gufo','gufo2','gufo3','franz'):
   body.pop('chat_template_kwargs',None);body.update(cache_capture=cache,cache_persist=False)
  if limit is not None:body['max_tokens']=limit
  if tools:body['tools']=tools;body['tool_choice']='auto'
  long_text=self.profile.get('ctx',0)>32768 and self.profile['engine']=='gufo2'
  show_status=False
  if long_text and (tools or limit is not None or sum(len(z.get('content')or'')for z in messages)>12000):
   counted=self.http('/v1/chat/completions/input_tokens',{k:v for k,v in body.items() if k not in ('stream','stream_options')},timeout=180)
   n=counted.get('input_tokens') if isinstance(counted,dict) else None
   if type(n)is not int or n<0:raise RuntimeError('엔진의 입력 토큰 계수 응답을 확인하세요.')
   if n>=self.profile['ctx'] or (limit and n+limit>self.profile['ctx']):raise ValueError(f"입력 {n:,}토큰과 요청한 출력을 담을 공간이 부족합니다. /clear로 첨부를 줄이거나 /new로 새 대화를 시작하세요.")
   if show and n>=32768:
    show_status=True
    print(f"\r입력 {n:,} / {self.profile['ctx']:,}토큰 · 남은 추론 및 답변 공간 {self.profile['ctx']-n:,}토큰",flush=True)
  status=_PrefillStatus(getattr(self,'log',None)if long_text else None)
  c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=86400 if self.profile.get('ctx',0)>32768 else 3600)
  first=visible=None;parts=[];calls={};stats={};usage={};done=False;finish='';start=time.perf_counter();rawhash=hashlib.sha256()
  try:
   if show_status:status.start()
   c.request('POST','/v1/chat/completions',json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.key})
   r=c.getresponse()
   if r.status!=200:raise RuntimeError((r.status,r.read(300).decode('utf8','replace')))
   for line in r:
    if not line.startswith(b'data:'):continue
    packet=line[5:].strip()
    if packet==b'[DONE]':done=True;break
    if not packet:continue
    v=json.loads(packet)
    if 'error'in v:raise RuntimeError('Local inference stream failed')
    stats=v.get('timings')or stats;usage=v.get('usage')or usage
    for z in v.get('choices',[]):
     delta=z.get('delta')or{};word=delta.get('content')or''
     fragment=delta.get('reasoning_content')or delta.get('reasoning')or''
     if word or fragment or delta.get('tool_calls'):
      if first is None:first=time.perf_counter()-start;status.stop()
     if fragment:rawhash.update(fragment.encode())
     if word:
      if visible is None and word.strip():visible=time.perf_counter()-start
      parts.append(word)
      if show:print(word,end='',flush=True)
     for t in delta.get('tool_calls')or[]:
      idx=t.get('index',0);a=calls.setdefault(idx,{'name':'','args':'','id':''})
      a['id']=t.get('id')or a['id'];fn=t.get('function')or{}
      a['name']+=fn.get('name')or'';a['args']+=fn.get('arguments')or''
     finish=z.get('finish_reason') or finish
  finally:c.close();status.stop()
  wall=time.perf_counter()-start
  if not done or not finish:raise RuntimeError('Incomplete stream')
  text=''.join(parts)
  rawhash.update(b'\0'+text.encode())
  count=usage.get('completion_tokens',stats.get('predicted_n',0))
  if self.profile['engine'] in ('gufo','gufo2','gufo3','franz'):
   perf=usage.get('gufo')or{}
   stats.update(predicted_n=count,predicted_per_second=usage.get('completion_tokens_per_second',stats.get('predicted_per_second')),predicted_ms=perf.get('decode_ms',stats.get('predicted_ms')),prompt_ms=perf.get('prefill_ms',stats.get('prompt_ms')),prompt_per_second=usage.get('prompt_tokens_per_second',stats.get('prompt_per_second')),draft_n=usage.get('draft_tokens',stats.get('draft_n',0)),draft_n_accepted=usage.get('draft_tokens_accepted',stats.get('draft_n_accepted',0)))
  row=dict(sec=round(wall,3),first=None if first is None else round(first,3),visible=None if visible is None else round(visible,3),finish=finish,tokens=count,prompt=usage.get('prompt_tokens'),cached=stats.get('cache_n',usage.get('prompt_tokens_details',{}).get('cached_tokens',0)),pp=stats.get('prompt_per_second'),promptMs=stats.get('prompt_ms'),tps=stats.get('predicted_per_second'),decodeN=stats.get('predicted_n'),decodeMs=stats.get('predicted_ms'),drafted=stats.get('draft_n',0),accepted=stats.get('draft_n_accepted',0),digest=rawhash.hexdigest(),final=hashlib.sha256(text.encode()).hexdigest(),count=len(calls))
  reuse=status.reused(row['prompt'])
  if reuse is not None:row.update(cached=reuse,reuseSource='session')
  row['rounds']=usage.get('gufo',{}).get('draft_rounds',stats.get('draft_rounds'))
  row['reasoningTokens']=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
  return row,text.strip(),[calls[k]for k in sorted(calls)]
@contextlib.contextmanager
def server(profile,label='session',port=0,key=None):
 exclusive()
 port=port or bindport()
 home,cmd=command(profile,port)
 key=key or secrets.token_hex(24)
 env={k:v for k,v in os.environ.items()if not k.upper().startswith(('LLAMA_ARG_','LLAMA_API_KEY','GGML_','GLIMMER_','GUFO_MUSE_','GUFO2_','GUFO3_'))}
 env['LLAMA_API_KEY']=key
 if profile['engine']in ('gufo','gufo2','gufo3','franz'):
  env.pop('LLAMA_API_KEY')
  if profile.get('fused'):env['GUFO_MUSE_FUSE_NORM']='1'
  if profile['engine']=='gufo3':env['GUFO3_Q6']=profile.get('precision','both')
  for option in filter(None,profile.get('accelerators','').split('+')):
   switch={'ffn':'FFN','head':'HEAD','dhead':'DHEAD','d1':'DRAFT','d2':'DRAFT','w8':'WAVES','w16':'WAVES','w32':'WAVES','depth':'DEPTH','copy':'COPY','trace':'TRACE'}[option]
   env['GUFO2_'+switch]=option[1:] if option[1:].isdigit() else '1'
  homekit=rock(BASE)
  env['ROCM_PATH']=env['HIP_PATH']=str(homekit)
  env['ROCM_KPACK_PATH']=str(homekit/'.kpack')
  env['HIPBLASLT_TENSILE_LIBPATH']=str(homekit/'bin/hipblaslt/library')
  env['ROCBLAS_TENSILE_LIBPATH']=str(homekit/'bin/rocblas/library')
 extra=(str(Path(cmd[0]).parent)+';'+str(homekit/'bin')+';')if profile['engine'] in ('gufo','gufo2','gufo3','franz')else''
 env['PATH']=extra+str(home)+';'+os.environ['SystemRoot']+'\\System32;'+os.environ['SystemRoot']
 env['TEMP']=env['TMP']=str(BASE/'run')
 handle=Local(port,key,profile)
 path=BASE/'logs'/(label+'-'+time.strftime('%m%d-%H%M%S')+'-'+secrets.token_hex(3)+'.log')
 then=time.monotonic()
 with path.open('xb')as log:
  process=subprocess.Popen(cmd,env=env,cwd=home,creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
  try:
   while time.monotonic()-then<240:
    if process.poll()is not None:raise RuntimeError(('Engine startup failed',process.returncode,str(path)))
    try:props=handle.http('/props',timeout=3)
    except (OSError,ValueError,http.client.HTTPException,RuntimeError):time.sleep(.4);continue
    loaded=Path(props.get('model_path',''))
    if not loaded.is_absolute():loaded=home/loaded
    if not loaded.samefile(PROFILES[profile['quant']]) or props.get('total_slots',1)!=1:raise RuntimeError('Wrong model instance')
    if profile['ctx']>32768 and profile['engine']in ('gufo2','stock'):
     slots=handle.http('/slots',timeout=15)
     if len(slots)!=1 or slots[0].get('n_ctx')!=profile['ctx']:raise RuntimeError('요청한 문맥 창 크기와 실제 서버 할당량이 다릅니다.')
    handle.startup=round(time.monotonic()-then,3);handle.log=path;handle.process=process
    print(now(),label,profile['quant'],profile['engine'],profile['depth'],'ready',handle.startup,flush=True)
    yield handle
    return
   raise TimeoutError(path)
  finally:
   if process.poll()is None:
    process.terminate()
    try:process.wait(timeout=25)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=8)
def options():
 parser=argparse.ArgumentParser()
 parser.add_argument('--check',action='store_true',help='프로필별 설치 파일과 gfx1151 장치 데이터를 검사하고 종료')
 parser.add_argument('--profile',choices=['default','fast','precision',*PROFILES],default='default')
 parser.add_argument('--depth',type=int)
 parser.add_argument('--effort',choices=['low','medium','high','xhigh'],default='low')
 parser.add_argument('--sampling',choices=['exact','native'],default='exact')
 parser.add_argument('--serve',action='store_true')
 parser.add_argument('--project',type=Path)
 parser.add_argument('--port',type=int,default=18263)
 args=parser.parse_args()
 if args.check:
  if not check_profiles():raise SystemExit(2)
  raise SystemExit(0)
 p=get_profile('api' if args.serve and args.profile=='default'else args.profile)
 if args.depth is not None:p['depth']=args.depth
 if args.serve and p['engine']in ('gufo','gufo2','gufo3','franz'):raise RuntimeError('API 실행에는 전용 Vulkan 프로필을 사용하세요.')
 return args,config(**p)
def main():
 args,p=options()
 from project_context import Files
 files=Files(args.project) if args.project else None
 if files:
  from edit_preview import Editor
  from coding import interactive
  editor=Editor(files)
 selected=[]
 print('Glimmer 1.5 · OpenUncensored ·',p['quant'],'·',p['engine'],'· DFlash2',p['depth'],'·',p['ctx'],'tokens ·',args.effort,'·',args.sampling)
 if p.get('w4a8'):print('W4A8 · Radeon 8060S · 전용 HIP 커널 사용')
 if not args.serve:print('모델을 불러오는 중입니다.',flush=True)
 with server(p,port=0 if p['engine']in ('gufo','gufo2','gufo3','franz')else args.port)as s:
  if args.serve:
   print(f'주소  http://127.0.0.1:{s.port}/v1\n모델  {MODEL}\n이번 세션의 키  {s.key}\nCtrl+C로 종료합니다.')
   while s.process.poll()is None:time.sleep(.5)
   return
  print('준비 완료 · %.1f초'%s.startup)
  print('종료 /exit   대화 초기화 /new   추론 강도 /low /medium /high /xhigh   누적 성능 /stats')
  print('생성 방식 /exact 또는 /native · 수치에는 모델 내부 추론이 포함됩니다.')
  stats=[]
  if files:print('소스 첨부 /read 상대경로 · 줄 범위 /read 상대경로#20-90 · Python 함수 /read src/main.py::ClassName.method   첨부 해제 /clear   변경 시 다시 첨부하세요.')
  if files:print('수정 제안 /edit 상대경로 · 직접 저장 /apply · 폐기 /discard · 원복 /undo')
  turns=[]
  while True:
   text=input('\n나 > ').strip()
   if not text:continue
   if text=='/exit':break
   if text=='/stats':
    if not stats:print('이 대화의 완료된 일반 요청이 없습니다.');continue
    seconds=sum(v['sec']for v in stats);tokens=sum(v['tokens']for v in stats)
    intervals=[(v['decodeMs'],v['tps'])for v in stats if v.get('tps')and v.get('decodeMs')]
    rate=sum(a*b for a,b in intervals)/max(1,sum(a for a,b in intervals))
    print('%d회 · 생성 %.2f TPS · 입력 대기 포함 %.2f TPS · 총 %.1f초 · %d토큰'%(len(stats),rate,tokens/max(seconds,.001),seconds,tokens))
    continue
   if text in ('/exact','/native'):
    args.sampling=text[1:];print(args.sampling);continue
   if text=='/new':
    turns.clear();selected.clear();stats.clear()
    if files:files.seen.clear();editor=Editor(files)
    continue
   if text=='/clear':selected.clear();continue
   if files and interactive(s,files,editor,text,args.effort,selected):continue
   if text.startswith('/read '):
    if not files:print('작업 폴더를 지정해 실행해 주세요.');continue
    try:
     name=text[6:].strip()
     preview=files.batch([name],[],long_read=p['ctx']>32768)
     if name not in selected:selected.append(name)
     print('선택됨',preview[0][1][0],str(preview[0][1][1])+'–'+str(preview[-1][1][2])+'행','· 전송 전 다시 확인합니다.')
    except (OSError,ValueError)as e:print(e)
    continue
   if text in ['/low','/medium','/high','/xhigh']:args.effort=text[1:];print(args.effort);continue
   try:pending=files.batch(selected,turns,long_read=p['ctx']>32768) if files else []
   except (OSError,ValueError) as e:print(e);continue
   packet='\n\n'.join([v[0]for v in pending if v[0]]+[text])
   messages=[*turns,{'role':'user','content':packet}]
   print('Glimmer > ',end='',flush=True)
   try:row,answer,_=s.ask(messages,effort=args.effort,show=True,temp=1 if args.sampling=='native'else 0)
   except (OSError,ValueError,RuntimeError)as e:
    print('요청 미완료',str(e)[:160]);continue
   print('\n%.1f초 · %.2f TPS · 입력 %s · 캐시 %s · 생성 %s'%(row['sec'],row['tps']or 0,row['prompt'],row['cached'],row['tokens']))
   if isinstance(row.get('prompt'),int):
    used=row['prompt']+row['tokens']
    print(f"문맥 {used:,} / {p['ctx']:,} 토큰 · {100*used/p['ctx']:.2f}%")
   if row.get('first')is not None:print('첫 토큰 %.2f초 · 전체 %.2f TPS'%(row['first'],row['tokens']/max(.001,row['sec'])))
   if row['finish']=='stop' and answer:
    stats.append(row)
    turns=messages+[{'role':'assistant','content':answer}]
    if files:files.commit(pending,turns)
    selected.clear()
if __name__=='__main__':
 try:main()
 except (KeyboardInterrupt,EOFError):pass
 except (RuntimeError,ValueError,OSError)as ex:print('실행 보류 또는 오류',ex,file=sys.stderr);sys.exit(2)

