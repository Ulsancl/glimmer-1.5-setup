"""Independent CPU audit via the unmodified Muse scalar GGML reader."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gufo_uniform import *
from build_env import ext
from glimmer import PROFILES

def reader():
    source_dir=ext/'third_party/gufo-qwen-kernels'
    wrap=folder/'reference.cpp'
    wrap.write_text(r"""
#include "ggml_dequant.hpp"
extern "C" __declspec(dllexport) int decode(int kind,const void* src,float* dst,size_t n){
  using namespace muse_glimmer::gufo_quant;
  if (kind==12) DequantizeQ4_K(src,dst,n);
  else if (kind==13) DequantizeQ5_K(src,dst,n);
  else if (kind==14) DequantizeQ6_K(src,dst,n);
  else return -1;
  return 0;
}
""",'utf8')
    invoke('gufo-uniform-reference',[kit/'lib/llvm/bin/clang-cl.exe','/nologo','/O2',
       '/std:c++20','/MT','/LD','/EHsc','/clang:-ffp-contract=off','/I'+str(source_dir),
       source_dir/'ggml_dequant.cpp',wrap,'/Fe:reference.dll'],folder)
    f=c.CDLL(str(folder/'reference.dll')).decode
    f.argtypes=[c.c_int,c.c_char_p,c.c_void_p,c.c_size_t]
    f.restype=c.c_int
    return f

def inspect(f,path,plan):
    loc={}
    _,tensors=header(path,loc)
    total=np.zeros(4)
    categories=collections.defaultdict(lambda:np.zeros(4))
    n=0
    with BF.open('rb',buffering=0)as origin,path.open('rb',buffering=0)as output:
        for name,ipos,length,_,_,code in plan:
            if not code:continue
            _,typ,off=tensors[name]
            width={12:144,13:176,14:210}[typ]
            chunks=[];values=[]
            groups=length//512
            for start in (0,(groups-16)//2,groups-16):
                origin.seek(ipos+start*512)
                values.append(origin.read(16*512))
                output.seek(loc['payload']+off+start*width)
                chunks.append(output.read(16*width))
            samples=b''.join(chunks)
            x=(np.frombuffer(b''.join(values),'<u2').astype('uint32')<<16).view('float32').reshape(-1,256)
            y=np.empty_like(x)
            require(f(typ,samples,y.ctypes.data,x.size)==0,name)
            if path==dest:
                s,m,q=unpack(samples)
                require(np.array_equal((s*q-m).view('uint32'),y.view('uint32')),name)
            e=y-x
            w=np.sqrt(np.mean(x*x,axis=1,keepdims=True))+np.abs(x)
            measures=np.array([np.sum(z,dtype='float64') for z in (x*x,e*e,w*x*x,w*e*e)])
            total+=measures;categories[name.split('.')[-2]]+=measures;n+=x.size
    return dict(weights=n,**summarize(total),by_projection={k:summarize(v)for k,v in categories.items()})

if __name__=='__main__':
    k=c.WinDLL('kernel32');k.GetCurrentProcess.restype=c.c_void_p
    require(k.SetPriorityClass(c.c_void_p(k.GetCurrentProcess()),0x40),'Failed to set idle priority')
    f=reader()
    _,plan=layout()
    results={}
    for name,file in [('Q4_U',dest),*((n,PROFILES[n]) for n in ('Q4_K_M','Q5_K_M','Q6_K'))]:
        result=inspect(f,file,plan)
        print(name,result['weights'],result['relative_l2'],result['weighted_relative_l2'],flush=True)
        results[name]=result
    save(base/'reports/gufo-uniform-comparison.json',results)
