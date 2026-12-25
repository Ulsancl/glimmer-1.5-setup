"""Stage checksum-locked Gufo and tokenizer dependencies in the Glimmer build directory only."""
import sys,tarfile,tomllib,urllib.request,urllib.parse,concurrent.futures as cf,io,re,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.resolve()))
from build_env import *
def vendor():
 pkgs={}
 for f in (gufo/'Cargo.lock',ext/'src/muse_glimmer/tokenizer-rs/Cargo.lock'):
  for row in tomllib.loads(f.read_text('utf8'))['package']:
   if 'source' not in row:continue
   assert row['source']=='registry+https://github.com/rust-lang/crates.io-index'
   name,ver=row['name'],row['version']
   assert re.fullmatch('[a-zA-Z0-9_.+-]+',name+ver)
   tag=name+'-'+ver
   if tag in pkgs:assert row['checksum']==pkgs[tag]['checksum']
   pkgs[tag]=row
 local={p.stem:p for d in (Path(os.environ['TEMP'])/'m5nano-d0fe7da/cargo-home',sdk/'cargo-home')for p in d.glob('registry/cache/*/*.crate')}
 directory=tmp/'vendor';directory.mkdir(exist_ok=True)
 def obtain(tag):
  rec=pkgs[tag];p=directory/tag;digest=rec['checksum'];meta=p/'.cargo-checksum.json'
  if meta.exists()and read(meta)['package']==digest:return
  if tag in local:data=local[tag].read_bytes()
  else:
   for i in range(3):
    try:
     url='https://static.crates.io/crates/'+rec['name']+'/'+tag+'.crate'
     with urllib.request.urlopen(url,timeout=23)as h:
      assert urllib.parse.urlparse(h.geturl()).hostname=='static.crates.io'
      data=h.read(33554432)
     break
    except OSError as e:
     if i==2:raise
     time.sleep(1+i)
  assert hashlib.sha256(data).hexdigest()==digest,tag
  checks={}
  with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz')as t:
   for m in t:
    if m.isdir():continue
    assert m.isfile() and m.name.startswith(tag+'/') and not ':'in m.name and m.size<64000000
    name=m.name[len(tag)+1:];f=p/name
    assert f.resolve().is_relative_to(p.resolve())and '..' not in Path(name).parts
    f.parent.mkdir(exist_ok=True,parents=True)
    raw=t.extractfile(m).read()
    checks[name]=hashlib.sha256(raw).hexdigest()
    if not f.exists()or sha(f)!=checks[name]:f.write_bytes(raw)
  save(meta,dict(files=checks,package=digest))
 errors=[]
 with cf.ThreadPoolExecutor(max_workers=2)as ex:
  tasks={ex.submit(obtain,k):k for k in pkgs}
  for i,f in enumerate(cf.as_completed(tasks)):
   try:f.result()
   except Exception as e:errors.append((tasks[f],str(e)[:130]))
   if i%30==29:print('checked',i+1,'of',len(pkgs),'errors',len(errors),flush=True)
 save(base/'logs'/'deps-checks.json',dict(locked=len(pkgs),errors=errors))
 if errors:raise RuntimeError(errors[:6])
 (tmp/'cargo').mkdir(exist_ok=True)
 (tmp/'cargo/config.toml').write_text('[source.crates-io]\nreplace-with="local-locked"\n[source.local-locked]\ndirectory="'+directory.as_posix()+'"\n[net]\noffline=true\n','utf8')
 print('complete',len(pkgs))
if __name__=='__main__':vendor()

