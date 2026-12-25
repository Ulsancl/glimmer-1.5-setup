"""Exercise the real CPU-only GGUF headers and hybrid descriptor selection."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gufo3_build import *

test=r'''
#include "muse_glimmer/gguf/hybrid.hpp"
#include <iostream>
using namespace muse_glimmer;
int main() {
  try {
    const auto& mode=hybrid::Mode();
    const auto high=OpenGgufFiles("models/Glimmer-OpenUncensored-Q4_H.gguf");
    const auto low=OpenGgufFiles("models/Glimmer-OpenUncensored-Q4_U.gguf");
    if (!hybrid::IsHybrid(high) || hybrid::IsHybrid(low) ||
        high.chat_template!=low.chat_template) return 2;
    int four=0,six=0,norm=0,body=0;
    for (const auto& orig: high.tensors) {
      const auto& t=hybrid::UseSibling(orig.role) ? low.Find(orig.role) : orig;
      if (t.dims!=orig.dims) return 3;
      if (IsVectorRole(t.role)) {
        if(t.type!=QuantType::kF32) return 4;
        ++norm;
      } else if (hybrid::Boundary(t.role)) {
        const bool want6=mode=="both" || ((mode=="head")== (t.role==GgufRole::kOutput));
        if(t.type!=(want6?QuantType::kQ6_K:QuantType::kQ4_K)) return 5;
        if(t.bytes!=(want6?1103182080ULL:756467712ULL)) return 6;
        if(want6) ++six; else ++four;
      } else {
        if(t.type!=QuantType::kQ4_K) return 7;
        ++four; ++body;
      }
    }
    std::cout << mode << " q4=" << four << " q6=" << six << " vectors=" << norm << " body=" << body << "\n";
    return body==416 && norm==313 && four+six==418 ? 0 : 8;
  } catch (const std::exception& e) {
    std::cerr<<e.what()<<"\n";return 9;
  }
}
'''

def run():
    d=work/'cpu';d.mkdir(exist_ok=True)
    main=d/'check.cpp';main.write_text(test,'utf8')
    spec=read(prior/'compile_commands.json')
    cmd=next(x['command']for x in spec if x['file'].endswith('/gguf/gguf_files.cpp'))
    args=cmd.split(' /Fo')[0].replace(str(previous.source),str(source)).split()
    invoke('gufo3-cpu-compile',[*args,'/Gy','/Focheck.obj','-c','--',main],d)
    rules=(prior/'build.ninja').read_text('utf8')
    files=rules.split('build '+archive+':')[1].splitlines()[0].split()
    objects=[prior/x for x in files if x.endswith(('gguf_config.cpp.obj','gguf_files.cpp.obj','components.cpp.obj'))]
    require(len(objects)==3,objects)
    line=rules.split('build gufo.exe gufo.lib:')[1].split('LINK_LIBRARIES = ')[1].splitlines()[0]
    libs=[]
    for name in line.split():
        if any(s in name.lower() for s in ('muse_glimmer','hip','rocblas','xrt_core')):continue
        p=prior/name
        libs.append(str(p)if p.exists()else name)
    invoke('gufo3-cpu-link',[binvc/'link.exe','/NOLOGO','/OPT:REF','/OUT:check.exe','check.obj',*objects,*libs],d)
    deps=imports(d/'check.exe')
    require(not any('hip' in n or 'rocblas' in n for n in deps),deps)
    audit={}
    for mode in ('both','embed','head','badmode'):
        environment=env()
        environment['GUFO3_Q6']=mode
        p=subprocess.run([d/'check.exe'],cwd=base,env=environment,capture_output=True,timeout=30,
                         creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        msg=(p.stdout+p.stderr).decode('utf8','replace').strip()
        print(p.returncode,msg)
        require(p.returncode==(9 if mode=='badmode'else 0),msg)
        if mode=='badmode':require('GUFO3_Q6 must be' in msg,msg)
        audit[mode]=msg
    save(base/'reports/gufo3-cpu.json',audit)

if __name__=='__main__':run()
