"""Generate a separate OpenUncensored uniform Q4_K target on the CPU only."""
import sys, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
import ctypes as c, math, struct, time, concurrent.futures, collections, secrets, hashlib
from gufo_package import header, require
from build_env import base, kit, invoke, save, sha, shutil
from glimmer import BF, now
from quant import shape
import numpy as np

folder=base/'native/gufo2'
source=base/'sources/gufo_uniform.cpp'
dll=folder/'uniform.dll'
dest=base/'models/Glimmer-OpenUncensored-Q4_U.gguf'
card=dest.with_name('Q4_U.json')
groupbytes=144
factors=b'\x01'*8+b'\x11'*4
workers=3
page=8*1024**2

def build():
    folder.mkdir(exist_ok=True)
    invoke('gufo-uniform-compile',[kit/'lib/llvm/bin/clang-cl.exe','/nologo','/O2','/clang:-O3',
        '/arch:AVX2','/std:c++20','/MT','/LD','/EHsc','/clang:-ffp-contract=off',source,
        '/Fe:uniform.dll'],folder)
    save(folder/'producer.json',{'source':sha(source),'dll':sha(dll)})

def load():
    import json
    require(json.loads((folder/'producer.json').read_text('utf8'))=={'source':sha(source),'dll':sha(dll)},'Rebuild the converter')
    fn=c.CDLL(str(dll)).convert
    fn.argtypes=[c.c_char_p,c.c_void_p,c.c_size_t,c.c_int]
    fn.restype=c.c_int
    return fn

def quantize(fn,raw,mode=1):
    require(len(raw)%512==0,'Unexpected partial input')
    n=len(raw)//512
    output=c.create_string_buffer(n*groupbytes)
    require(fn(raw,output,n,mode)==0,'Non-finite weight or unsupported magnitude')
    return output.raw

def unpack(raw):
    b=np.frombuffer(raw,'u1').reshape(-1,144)
    params=b[:,:4].copy().view('<f2').astype('float32')
    require(np.isfinite(params).all() and (params>=0).all(),'Invalid FP16 parameters')
    require((b[:,4:16]==np.frombuffer(factors,'u1')).all(),'Invalid uniform factors')
    lanes=b[:,16:].reshape(-1,4,32)
    q=np.concatenate((lanes&15,lanes>>4),axis=2).reshape(-1,256)
    return params[:,:1],params[:,1:],q

def compare(src,out):
    x=(np.frombuffer(src,'<u2').astype('uint32')<<16).view('float32').reshape(-1,256)
    s,m,q=unpack(out)
    expected=np.clip(np.rint((x+m)/np.where(s>0,s,1)),0,15)
    require(np.array_equal(expected,q),'Unexpected nibble, scale or input order')
    diff=s*q-m-x
    weight=np.sqrt(np.mean(x*x,axis=1,keepdims=True))+np.abs(x)
    return np.array([np.sum(z,dtype='float64') for z in (x*x,diff*diff,weight*x*x,weight*diff*diff)])

def layout():
    loc={}
    meta,tensors=header(BF,loc)
    require(meta['general.file_type']==32 and meta['general.quantization_version']==2,'BF16 metadata')
    require(BF.stat().st_size==55725521600,'Original BF16 size')
    start=loc['payload']
    with BF.open('rb') as h:
        data=bytearray(h.read(start))
    struct.pack_into('<I',data,loc['general.file_type'],14)
    pos=0
    plan=[]
    for name,(dims,typ,offset) in sorted(tensors.items(),key=lambda it:it[1][2]):
        count=math.prod(dims)
        if typ==30:
            require(len(dims)==2 and dims[0] in (4096,6656,19968) and dims[1]%16==0 and dims[1]<=202048,name)
            insize,outsize,code=count*2,count//256*144,12
        else:
            require(typ==0 and len(dims)==1,name)
            insize=outsize=count*4
            code=0
        require(pos%32==offset%32==0 and (not plan or plan[-1][1]+plan[-1][2]<=start+offset),name)
        struct.pack_into('<IQ',data,loc[name],code,pos)
        plan.append((name,start+offset,insize,start+pos,outsize,code))
        pos+=outsize
    require(collections.Counter(it[-1]for it in plan)=={0:313,12:418},'Unexpected tensor types')
    return data,plan

def summarize(v):
    return dict(relative_l2=float(math.sqrt(v[1]/v[0])),weighted_relative_l2=float(math.sqrt(v[3]/v[2])))

def samples(fn,plan,candidate=None):
    # Compare binary16 parameters, every code, and independent CPU dequantization
    # on three spans in every matrix, including both the first and final blocks.
    naive=np.zeros(4); optimized=np.zeros(4); rows=[]; groups=0
    from contextlib import nullcontext
    with BF.open('rb',buffering=0) as src,(candidate.open('rb',buffering=0) if candidate else nullcontext()) as out:
        for name,ipos,length,opos,olen,code in plan:
            if not code:
                if out:
                    src.seek(ipos);out.seek(opos)
                    require(src.read(length)==out.read(olen),'Vector altered '+name)
                continue
            n=length//512
            span=16
            pieces=[]; stored=[]
            for block in (0,(n-span)//2,n-span):
                src.seek(ipos+block*512);pieces.append(src.read(span*512))
                if out:
                    out.seek(opos+block*144);stored.append(out.read(span*144))
            raw=b''.join(pieces)
            encoded=quantize(fn,raw)
            if out:
                require(encoded==b''.join(stored),'Stored sample mismatch '+name)
            baseline=compare(raw,quantize(fn,raw,0))
            actual=compare(raw,encoded)
            require(actual[3]<=baseline[3]*1.00001+1e-16,'Weighted error regression '+name)
            naive+=baseline; optimized+=actual;groups+=len(raw)//512
            rows.append(dict(name=name,**summarize(actual)))
    result=dict(matrices=len(rows),groups=groups,weights=groups*256,
                naive=summarize(naive),optimized=summarize(optimized),
                worst=sorted(rows,key=lambda x:x['relative_l2'],reverse=True)[:6])
    print(now(),result,flush=True)
    require(len(rows)==418 and result['optimized']['relative_l2']<.16,'Abnormal reconstruction')
    save(base/'reports'/('gufo-uniform-disk.json' if candidate else 'gufo-uniform-pilot.json'),dict(**result,details=rows))
    return result

def write(fn,temp,data,plan):
    import queue
    with BF.open('rb',buffering=0) as src,temp.open('xb',buffering=0) as out,concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        pending=collections.deque()
        require(out.write(data)==len(data),'Short header write')
        def flushone():
            pos,job=pending.popleft()
            blob=job if isinstance(job,bytes) else job.result()
            require(out.tell()==pos and out.write(blob)==len(blob),'Output position or short write')
        for index,(name,ipos,length,opos,olen,code) in enumerate(plan):
            src.seek(ipos)
            if index%40==0:print(now(),index,'/ 731',name,'bytes',opos,flush=True)
            for offset in range(0,length,page):
                size=min(page,length-offset)
                raw=src.read(size)
                require(len(raw)==size,'Short BF16 read')
                if code:
                    pending.append((opos+offset//512*144,pool.submit(quantize,fn,raw)))
                else:
                    pending.append((opos,raw))
                if len(pending)>=workers*2:flushone()
        while pending:flushone()
        os.fsync(out.fileno())

def audit(file,data,plan):
    digest=hashlib.sha256()
    checked=0
    with file.open('rb',buffering=0) as f:
        blob=f.read(len(data));digest.update(blob)
        require(blob==data,'GGUF header changed')
        for name,_,_,pos,length,code in plan:
            require(f.tell()==pos,name)
            step=144*65536
            for off in range(0,length,step):
                blob=f.read(min(step,length-off));digest.update(blob)
                require(len(blob)==min(step,length-off),name)
                if code:
                    a=np.frombuffer(blob,'u1').reshape(-1,144)
                    require((a[:,4:16]==np.frombuffer(factors,'u1')).all(),name)
                    require((a[:,1:4:2]<124).all(),name)
                    checked+=len(a)
        require(not f.read(1),'Trailing bytes')
    return digest.hexdigest(),checked

def main():
    k=c.WinDLL('kernel32')
    k.GetCurrentProcess.restype=c.c_void_p
    require(k.SetPriorityClass(c.c_void_p(k.GetCurrentProcess()),0x40),'Failed to set idle priority')
    if sys.argv[1:]==['build']:
        build()
    fn=load()
    original=shape(BF)
    initial=BF.stat().st_mtime_ns
    data,plan=layout()
    if sys.argv[1:] in (['build'],['pilot']):
        samples(fn,plan)
        return
    require(sys.argv[1:]==['convert'],'Use build, pilot or convert')
    require(not dest.exists() and not card.exists() and shutil.disk_usage(folder).free>24*2**30,'Existing result or insufficient storage')
    path=folder/('Q4_U-'+secrets.token_hex(5)+'.partial')
    print(now(),'Starting CPU conversion',path.name,flush=True)
    t=time.perf_counter()
    write(fn,path,data,plan)
    print(now(),'Checking all block headers',flush=True)
    info=shape(path)
    require(info['shape']==original['shape'] and info['float32_names']==original['float32_names'] and info['types']=={0:313,12:418},'Output layout mismatch')
    digest,blocks=audit(path,data,plan)
    quality=samples(fn,plan,path)
    require(BF.stat().st_mtime_ns==initial and not dest.exists() and not card.exists(),'Files changed while converting')
    info.update(size=path.stat().st_size,sha256=digest,origin=BF.name,origin_mtime=initial,quant='Q4_U',
        producer=sha(dll),source=sha(source),seconds=round(time.perf_counter()-t,3),valid=True,
        uniform_groups=blocks,sample=quality,method='Independent uniform Q4_K post-training quantization, 256 values per affine grid')
    path.rename(dest)
    info['mtime']=dest.stat().st_mtime_ns
    save(card,info)
    print(now(),'Published',dest.name,digest,info['seconds'],flush=True)

if __name__=='__main__':
    main()
