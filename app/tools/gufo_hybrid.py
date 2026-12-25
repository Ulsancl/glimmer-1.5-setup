"""Q4_H = Q4_U trunk plus the original, byte-for-byte Q6_K embedding and head."""
from pathlib import Path
import sys, ctypes as c, struct, time, hashlib, shutil, math, secrets
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gufo_package import header,require
from glimmer import BASE,save,read,sha,now
from quant import shape

models=BASE/'models'
work=BASE/'native/gufo3'
q4_file=models/'Glimmer-OpenUncensored-Q4_U.gguf'
q6_file=models/'Glimmer-OpenUncensored-Q6_K.gguf'
output=models/'Glimmer-OpenUncensored-Q4_H.gguf'
manifest=models/'Q4_H.json'
high={'output.weight','token_embd.weight'}
span=4*1024**2

def verify_source(file,key,digest):
    doc=read(models/(key+'.json'))
    require(file.is_file() and not file.is_symlink() and doc['valid'] and doc['quant']==key,key)
    require(doc['size']==file.stat().st_size and doc['mtime']==file.stat().st_mtime_ns,key)
    require(doc['sha256']==digest,key)
    return doc

def start():
    k=c.WinDLL('kernel32')
    k.GetCurrentProcess.restype=c.c_void_p
    require(k.SetPriorityClass(c.c_void_p(k.GetCurrentProcess()),0x40),'idle priority')
    require(not manifest.exists() and not output.exists() and shutil.disk_usage(models).free>24*1024**3,'Existing result or inadequate space')
    work.mkdir(exist_ok=True)
    temp=work/('Q4_H-'+secrets.token_hex(4)+'.partial')
    t=time.perf_counter()
    q4=verify_source(q4_file,'Q4_U','76c0ec4895c5205a61afd28c5cd6846d2e4aec7af1985f78360dd381a6b287d0')
    q6=verify_source(q6_file,'Q6_K','4a139cd813d4dcb077f37b04a5a60595f44a54c2f4b655a855182145230c049c')
    for key in ('origin','origin_mtime','shape','float32_names'):
        require(q4[key]==q6[key],key)
    p4,p6={},{}
    m4,a=header(q4_file,p4)
    m6,b=header(q6_file,p6)
    for key in ('general.architecture','general.name','tokenizer.ggml.tokens','tokenizer.chat_template'):
        require(m4[key]==m6[key],key)
    require(len(a)==len(b)==731 and set(a)==set(b),'tensor names')
    data=bytearray()
    with q4_file.open('rb')as f:data.extend(f.read(p4['payload']))
    # This is a mixed Q4_K file. The tensor directory is authoritative.
    struct.pack_into('<I',data,p4['general.file_type'],15)
    entries=[]
    at=0
    for name,(dims,kind,offset) in sorted(a.items(),key=lambda entry:entry[1][2]):
        six,ty6,off6=b[name]
        require(dims+[1]*(4-len(dims))==six+[1]*(4-len(six)) and (kind,ty6) in ((0,0),(12,14)),name)
        use6=name in high
        if use6:require(dims==[6656,202048] and ty6==14,name)
        ty=ty6 if use6 else kind
        n=math.prod(dims)
        length=n*4 if not ty else n//256*(144 if ty==12 else 210)
        src=p6['payload']+off6 if use6 else p4['payload']+offset
        require(length%32==at%32==0,name)
        struct.pack_into('<IQ',data,p4[name],ty,at)
        entries.append((name,use6,src,length,at+len(data)))
        at+=length
    require(at+len(data)==16379702464,'unexpected size')
    print(now(),'copying',len(entries),'tensors',flush=True)
    hashes={};whole=hashlib.sha256()
    with q4_file.open('rb',buffering=0) as f4,q6_file.open('rb',buffering=0) as f6,temp.open('xb',buffering=0) as out:
        require(out.write(data)==len(data),'header write')
        whole.update(data)
        for i,(name,use6,pos,length,startpos)in enumerate(entries):
            src=f6 if use6 else f4
            require(out.tell()==startpos,name)
            src.seek(pos)
            h=hashlib.sha256()
            for offset in range(0,length,span):
                count=min(span,length-offset)
                raw=src.read(count)
                require(len(raw)==count and out.write(raw)==count,name)
                h.update(raw);whole.update(raw)
            hashes[name]=h.hexdigest()
            if i%150==0:print(now(),i,'of',len(entries),flush=True)
        import os
        os.fsync(out.fileno())
    info=shape(temp)
    require(info['types']=={0:313,12:416,14:2} and info['shape']==q4['shape'] and info['float32_names']==q4['float32_names'],'output geometry')
    print(now(),'verifying all payloads',flush=True)
    audit=hashlib.sha256()
    with temp.open('rb',buffering=0)as f:
        raw=f.read(len(data));require(raw==data,'output header');audit.update(raw)
        for name,_,_,length,startpos in entries:
            h=hashlib.sha256()
            require(f.tell()==startpos,name)
            for offset in range(0,length,span):
                raw=f.read(min(span,length-offset))
                h.update(raw);audit.update(raw)
            require(h.hexdigest()==hashes[name],name)
        require(not f.read(1) and audit.digest()==whole.digest(),'output checksum')
    require(q4['mtime']==q4_file.stat().st_mtime_ns and q6['mtime']==q6_file.stat().st_mtime_ns,'source changed')
    require(not manifest.exists() and not output.exists(),'existing result')
    info.update(size=temp.stat().st_size,sha256=whole.hexdigest(),origin=q4['origin'],origin_mtime=q4['origin_mtime'],
                quant='Q4_H',producer=sha(Path(__file__)),seconds=round(time.perf_counter()-t,3),valid=True,
                inputs={'Q4_U':q4['sha256'],'Q6_K':q6['sha256']},
                q6_tensors={key:hashes[key]for key in sorted(high)},verified_tensors=len(hashes))
    temp.rename(output)
    info['mtime']=output.stat().st_mtime_ns
    save(manifest,info)
    save(BASE/'reports/gufo3-hashes.json',hashes)
    print(now(),info['size'],info['sha256'],info['seconds'],flush=True)

if __name__=='__main__':start()
