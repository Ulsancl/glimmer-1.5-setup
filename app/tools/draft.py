from pathlib import Path
import urllib.request,urllib.parse,urllib.error,hashlib,time,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from glimmer import BASE,save,sha
filename='dflash-Muse-Glimmer-1.5-30B-Q4_K_M.gguf'
url='https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF/resolve/1491ead86f7115fd71108463163dbe4382e749d1/'+filename
expected='06617fd223cfaaa9ced6eb06d926a63e28b91f3ddfe9601de39933203f0e4be9'
size=1883987232
class Follow(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  url=urllib.parse.urlparse(newurl)
  assert url.scheme=='https' and (url.hostname.endswith('.hf.co')or url.hostname.endswith('.huggingface.co'))
  if headers.get('X-Linked-Etag'):assert headers['X-Linked-Etag'].strip('"')==expected
  if headers.get('X-Linked-Size'):assert int(headers['X-Linked-Size'])==size
  return super().redirect_request(req,fp,code,msg,headers,newurl)
def main():
 out=BASE/'models'/filename
 if out.exists():assert sha(out)==expected;return
 tmp=out.with_suffix('.partial');fetch=urllib.request.build_opener(Follow)
 for i in range(4):
  n=tmp.stat().st_size if tmp.exists() else 0
  if n==size:break
  try:
   req=urllib.request.Request(url,headers={'Range':f'bytes={n}-'}if n else {})
   with fetch.open(req,timeout=90)as stream:
    if n:assert stream.status==206 and stream.headers.get('Content-Range','').startswith('bytes '+str(n)+'-')
    if stream.headers.get('Content-Length'):assert int(stream.headers['Content-Length'])==size-n
    start=time.monotonic();count=0
    with tmp.open('ab')as f:
     while chunk:=stream.read(512*1024):
      count+=len(chunk)
      assert count+n<=size
      f.write(chunk)
      time.sleep(max(0,count/(3*1024**2)-(time.monotonic()-start)))
      if not count%(128*2**20):print(n+count,'of',size,flush=True)
  except (OSError,urllib.error.URLError)as ex:
   print(type(ex).__name__,getattr(ex,'code',None));time.sleep(2+i*3)
 assert tmp.stat().st_size==size and sha(tmp)==expected
 with tmp.open('rb')as f:assert f.read(4)==b'GGUF'
 tmp.rename(out)
 save(BASE/'reports/drafter.json',dict(source=url,sha256=expected,bytes=size,verified=True))
 print('verified',filename,flush=True)
if __name__=='__main__':main()
