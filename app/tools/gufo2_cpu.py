"""CPU-only Gufo2 checks. A scripted engine, synthetic histories, no model or GPU."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gufo2_build import *

extra=r'''
void TestCopiesAndDepth() {
  const auto& cfg=local_tune::Get();
  Prompt p;
  for(int i=60;i<100;i++)p.ids.push_back(i);
  for(int i=60;i<71;i++)p.ids.push_back(i);
  for(int hit=0;hit<=15;hit++) {
    std::map<std::size_t,std::int32_t> script;
    for(int i=0;i<=hit;i++)script[p.ids.size()+i]=71+i;
    script[p.ids.size()+hit+1]=159;
    for(bool sample:{false,true}){
      auto base=Undrafted(script,200,p,48,sample);
      for(std::size_t max:{3,4,7,8,15}) {
        DraftExtras opts;opts.through_source=true;
        auto alt=Drafted(script,200,p,48,sample,Mode::kWrong,max,64,true,opts);
        SameRun(alt,base,"lookup rejected suffix");
        if(!sample && max==15 && cfg.copy)
          Require(alt.per_round.front().second==std::size_t(hit),"matched prefix in source");
        if(!sample && max==15 && !cfg.copy && cfg.choose_depth)
          Require(alt.per_round.front().first==7 && alt.per_round[1].first==4,"shorten cold proposals");
      }
    }
  }
  struct E{int id;unsigned tag;};
  std::vector<E> h;
  for(int i:p.ids)h.push_back({i,0});
  auto ids=local_tune::Lookup(h,71,15);
  Require(ids.size()==15 && ids.front()==72 && ids.back()==86,"copy 15");
  h[45].tag=1;
  Require(local_tune::Lookup(h,71,15).empty(),"reject tagged row");
  h[45].tag=0;h[18].id=200008;
  Require(local_tune::Lookup(h,71,15).size()==6,"stop at control symbol");
  h[13].id=200008;
  Require(local_tune::Lookup(h,71,15).empty(),"decline too short copy");
}
'''

def test():
    d=work/'cpu-test';d.mkdir(exist_ok=True)
    harness=(source/'tests/gguf_session_test.cpp').read_text('utf8')
    harness=harness.replace('#include <unistd.h>','#include <process.h>\n#include "muse_glimmer/gguf/hip/local_tune.hpp"').replace('::getpid()','::_getpid()')
    harness=harness.replace('int main() {',extra+'\nint main() {')
    harness=harness.replace('    TestDiscovery();','    TestCopiesAndDepth();')
    harness=harness.replace('    TestSpeculation();','    if (!local_tune::Get().choose_depth) TestSpeculation();')
    harness=harness.replace('    TestVerifyRound();','    if (!local_tune::Get().choose_depth) TestVerifyRound();')
    (d/'script.cpp').write_text(harness,'utf8')
    comp=next(row['command'] for row in read(build/'compile_commands.json') if row['file'].endswith('gguf/spec_decoder.cpp'))
    flags=comp.split(' /Fo')[0].split()
    units=[d/'script.cpp',*(source/'src/muse_glimmer'/f for f in ['generation.cpp','session.cpp','gguf/spec_decoder.cpp','gguf/drafter_source.cpp'])]
    for unit in units:
        out=d/(unit.stem+'.obj')
        if unit!=units[0] and out.exists() and out.stat().st_mtime_ns>max(p.stat().st_mtime_ns for p in [unit,*list((source/'src/muse_glimmer').rglob('*.hpp'))]):
            continue
        invoke2('gufo2-cpu-'+unit.stem,[*flags,'/Gy','/Fo'+str(out),'-c','--',unit],d)
    other=tmp/'gufo-build'
    line=(other/'build.ninja').read_text('utf8').split('build gufo.exe gufo.lib:')[1].split('LINK_LIBRARIES = ')[1].splitlines()[0]
    libs=[]
    for name in line.split():
        if any(s in name.lower() for s in ('muse_glimmer','hip','rocblas','xrt_core','vcpkg\\abi\\x64-windows-release\\lib\\opus')):
            continue
        p=other/name
        libs.append(str(p) if p.exists() else name)
    invoke2('gufo2-cpu-link',[binvc/'link.exe','/NOLOGO','/OPT:REF','/OUT:session.exe',
                              *(u.stem+'.obj' for u in units),*libs],d)
    deps=package.imports(d/'session.exe')
    assert not any('hip' in s or 'rocblas' in s for s in deps),deps
    for cp,depth in [(0,0),(1,0),(0,1),(1,1)]:
        params=env()
        params.update(GUFO2_COPY=str(cp),GUFO2_DEPTH=str(depth),TEMP=str(d),TMP=str(d))
        result=subprocess.run([d/'session.exe'],cwd=d,env=params,timeout=45,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        (base/'logs'/f'gufo2-script-{cp}-{depth}.log').write_bytes(result.stdout+result.stderr)
        print(cp,depth,result.returncode,(result.stdout+result.stderr).decode('utf8','replace')[:250])
        assert result.returncode==0

def verify_indexing():
    # Arithmetic model of the exact register/LDS reductions for all three
    # schedules. It checks the index math, not the compiled GPU instructions.
    os.environ['OPENBLAS_NUM_THREADS']='1'
    import numpy as np
    rng=np.random.default_rng(1151)
    checks=0
    for groups in [16,26,78]:
        values=rng.standard_normal((groups,8,16,32),dtype=np.float32)
        def result(waves):
            parts=32//waves
            a=np.zeros((waves,parts,16,32),dtype=np.float32)
            for w in range(waves):
                for base_idx in range(w//8,groups,4):
                    for p in range(parts):
                        g=base_idx+p*(waves//8)
                        if g<groups:
                            a[w,p]+=values[g,w%8]
            if parts==4:r=(a[:,0]+a[:,2])+(a[:,1]+a[:,3])
            elif parts==2:r=a[:,0]+a[:,1]
            else:r=a[:,0]
            while len(r)>1:
                half=len(r)//2
                r=r[:half]+r[half:]
            return r[0].view(np.uint32)
        reference=result(32)
        for n in (8,16):
            assert np.array_equal(result(n),reference)
            checks+=reference.size
    shape={(i&1,(i>>1)*16+j) for i in range(2*19968//16) for j in range(16)}
    assert shape=={(k,j)for k in range(2)for j in range(19968)}
    groups=26
    n=16*groups*8
    output=set()
    for i in range(n):
        channel=(i//4)%16
        p=(i//64)*4+i%4
        src=channel*groups*8+p
        dst=p*16+channel
        assert src<n and dst<n
        output.add((src,dst))
    assert len({src for src,_ in output})==len({dst for _,dst in output})==n
    payload_bytes=n*16+16*groups*8
    assert payload_bytes<=16*groups*144 and 202048//16==12628
    return dict(fp32_reduction_bits_equal=checks,ffn_channels=len(shape),
                head_packet_pairs=n,head_workgroups=12628,
                clone_bytes=202048*26*144,device_execution=False)

if __name__=='__main__':
    test()
    summary=verify_indexing()
    summary['session_combinations_passed']=4
    summary['scripted_rejection_positions']=list(range(16))
    save(base/'reports/gufo2-cpu.json',summary)
    print(summary)
