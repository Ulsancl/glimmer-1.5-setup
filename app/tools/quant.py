"""Independent BF16 -> GGUF copies. No conversion from an already quantized file."""
from pathlib import Path
import sys,os,subprocess,time,struct,hashlib,collections,shutil,json
sys.path.insert(0,str(Path(__file__).parent.parent.resolve()))
from glimmer import *
def shape(file):
 # Parse only the GGUF directory; never map the tensor payload to score a file.
 with file.open('rb') as h:
  def readn(n):
   v=h.read(n)
   if len(v)!=n:raise ValueError('truncated GGUF')
   return v
  def u(n=4):return int.from_bytes(readn(n),'little')
  def text():
   n=u(8)
   if n>128000000:raise ValueError('invalid GGUF text')
   return readn(n)
  def skip(typ,m=1):
   spans={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
   if typ in spans:h.seek(spans[typ]*m,1)
   elif typ==8:
    for i in range(m):h.seek(u(8),1)
   elif typ==9:
    for i in range(m):
     kind=u();count=u(8)
     if count>10000000:raise ValueError('bad array')
     skip(kind,count)
   else:raise ValueError('metadata type')
  assert readn(4)==b'GGUF' and u()==3
  count=u(8);meta=u(8)
  assert 100<count<100000 and 8<meta<3000
  values={}
  for _ in range(meta):
   key=text().decode();kind=u()
   if kind==8 and key in ('general.architecture',):values[key]=text().decode()
   elif kind==4 and key in ('general.alignment','general.file_type','muse-glimmer.block_count'):values[key]=u()
   else:skip(kind)
  dims={};storage=collections.Counter();last=0;segments=[];types={}
  blocks={0:(1,4),1:(1,2),30:(1,2),12:(256,144),13:(256,176),14:(256,210),8:(32,34)}
  for _ in range(count):
   name=text().decode();nd=u();assert 0<nd<=4
   ds=[u(8)for i in range(nd)];kind=u();off=u(8)
   assert name not in dims and all(0<x<10000000 for x in ds)
   # ggml's quantizer writes GGML_MAX_DIMS. Implicit trailing axes
   # in an original rank-1 or rank-2 tensor each have extent one.
   dims[name]=ds+[1]*(4-nd);storage[kind]+=1;last=max(last,off)
   block,stride=blocks[kind]
   assert ds[0]%block==0,name
   length=__import__('math').prod(ds)//block*stride
   segments.append((off,off+length,name));types[name]=kind
  align=values.get('general.alignment',32);start=(h.tell()+align-1)//align*align
  assert align and align<=65536 and align&(align-1)==0
  end=0
  for offset,right,name in sorted(segments):
   assert offset%align==0 and offset>=end and right>offset,(name,offset,right,end)
   end=right
  assert 0<=file.stat().st_size-start-end<align,(file.stat().st_size,start,end)
  assert values['muse-glimmer.block_count']==52 and len(dims)==731
  arch=values['general.architecture']
  assert arch=='muse-glimmer',arch
  return {'meta':values,'tensors':len(dims),'shape':hashlib.sha256(json.dumps(dims,sort_keys=True).encode()).hexdigest(),'types':dict(storage),'float32_names':hashlib.sha256(json.dumps(sorted(k for k,v in types.items() if v==0)).encode()).hexdigest(),'payloadEnd':start+end}
def convert(name,threads):
 assert name in ('Q4_K_M','Q5_K_M','Q6_K')and 1<=threads<=8
 target=PROFILES[name];card=target.parent/(name+'.json')
 if target.exists():
  m=read(card)
  if not m.get('valid')or target.stat().st_mtime_ns!=m['mtime'] or target.stat().st_size!=m['size']:raise RuntimeError('file changed')
  print('already complete',name,flush=True);return
 check(BF);check(DRAFT)
 if shutil.disk_usage(BASE).free<50*2**30:raise RuntimeError('Low free space')
 original=shape(BF)
 temp=target.parent/(name+'.'+secrets.token_hex(5)+'.tmp.gguf')
 start=time.perf_counter()
 env={key:value for key,value in os.environ.items()if not key.upper().startswith(('GGML_', 'LLAMA_ARG_','LLAMA_API_KEY','M5_LAB_'))}
 env['PATH']=str(STOCK)+';'+os.environ['SystemRoot']+'\\System32;'+os.environ['SystemRoot']
 env['TMP']=env['TEMP']=str(BASE/'run')
 print(now(),'quantize',name,threads,flush=True)
 log=BASE/'logs'/('quant-'+temp.stem+'.log')
 with log.open('xb')as f:
  cmd=[check(STOCK/'llama-quantize.exe'),'--max-buffer-size','384',BF,temp,name,str(threads)]
  subprocess.run(cmd,cwd=STOCK,env=env,stdout=f,stderr=f,stdin=subprocess.DEVNULL,creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS|subprocess.CREATE_NO_WINDOW,check=True,timeout=6000)
 finish(name,temp,time.perf_counter()-start,original)
def finish(name,temp,elapsed,original):
 target=PROFILES[name];card=target.parent/(name+'.json')
 assert temp.resolve().parent==target.parent.resolve() and temp.name.startswith(name+'.') and temp.name.endswith('.tmp.gguf') and not temp.is_symlink()
 info=shape(temp)
 assert info['shape']==original['shape'] and info['tensors']==original['tensors'] and info['float32_names']==original['float32_names']
 assert { 'Q4_K_M':12,'Q5_K_M':13,'Q6_K':14 }[name] in info['types']
 assert 12*10**9<temp.stat().st_size<28*10**9
 info.update(size=temp.stat().st_size,sha256=sha(temp),origin=BF.name,origin_mtime=BF.stat().st_mtime_ns,quant=name,producer=sha(STOCK/'llama-quantize-impl.dll'),seconds=round(elapsed,2),valid=True)
 if target.exists():raise FileExistsError(target)
 temp.rename(target)
 info['mtime']=target.stat().st_mtime_ns;save(card,info)
 print(now(),name,info['size'],info['tensors'],info['seconds'],flush=True)
if __name__=='__main__':
 if sys.argv[1]=='meta':print(shape(BF))
 else:
  exclusive()
  for n in sys.argv[2:]:convert(n,int(sys.argv[1]))

