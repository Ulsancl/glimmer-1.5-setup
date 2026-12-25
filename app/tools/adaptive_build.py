import sys,difflib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.resolve()))
from build_env import *
def patch():
 copyll()
 # Even an empty UI table requires both generator templates. The local tree omits them.
 archive=base/'sources/llama-53e4a1.zip'
 if sha(archive)!='362edff6bf0ac59208083b2d6dcd6d0dc6027a6deb75e7923d98907eebcb95e5':
  raise RuntimeError('Unexpected llama.cpp source archive')
 with zipfile.ZipFile(archive) as z:
  for name in ('ui/apps/chat/ui.h.in','ui/apps/chat/ui.cpp.in'):
   data=z.read('llama.cpp-'+LLAMA+'/'+name)
   dst=ll/name
   if not dst.exists():dst.write_bytes(data)
   elif dst.read_bytes()!=data:raise RuntimeError('Changed UI generator template: '+name)
 shutil.copy2(base/'sources/glimmer_adaptive.hpp',ll/'common/glimmer_adaptive.hpp')
 old=(llroot/'common/speculative.cpp').read_text('utf8')
 start=old.index('struct common_speculative_impl_draft_dflash2 final')
 end=old.index('// LiliCorr:',start)
 s=old[start:end]
 changes=[
 ('    int32_t selector_top_k = 0;', '    int32_t selector_top_k = 0;\n    std::vector<glimmer_window> windows;'),
 ('        dflash2_rng.resize(n_seq);','        windows.resize(n_seq);\n        dflash2_rng.resize(n_seq);'),
 ('            dflash2_seed[seq_id] = -1;', '            dflash2_seed[seq_id] = -1;\n            windows[seq_id].reset(params.n_max);'),
 ('            const int32_t n_draft = params.n_max;', '''            // Multi-sequence DFlash2 convolutions reshape the batch into equal-sized blocks.
            const int32_t n_draft = n_seq == 1
                ? std::min<int32_t>(params.n_max, windows[seq_id].next(dp.n_max, params.n_min))
                : params.n_max;'''),
 ('            if (result.size() < (size_t) params.n_min) {','            windows[seq_id].offered = (int)result.size();\n            if (result.size() < (size_t) params.n_min) {\n                windows[seq_id].offered=0;'),
 ]
 for a,b in changes:
  assert s.count(a)==1,(s.count(a),a)
  s=s.replace(a,b)
 i=s.rindex('};\n')
 s=s[:i]+'''    void accept(llama_seq_id seq_id, uint16_t count, bool other) override {
        if (seq_id < 0 || seq_id >= (llama_seq_id)windows.size()) return;
        if (!other) windows[seq_id].accept(count);
    }
'''+s[i:]
 new=old[:start]+s+old[end:]
 new=new.replace('#include "speculative.h"', '#include "speculative.h"\n#include "glimmer_adaptive.hpp"',1)
 (ll/'common/speculative.cpp').write_text(new,'utf8',newline='\n')
 (base/'sources/adaptive.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/common/speculative.cpp',tofile='b/common/speculative.cpp')),'utf8',newline='\n')
def configure():
 args=[cmake,'-S',ll,'-B',tmp/'ll-build',*flags(),'-DLLAMA_BUILD_TESTS=OFF','-DGGML_NATIVE=OFF','-DGGML_BACKEND_DL=ON','-DGGML_CPU=ON','-DLLAMA_BUILD_TOOLS=ON','-DBUILD_SHARED_LIBS=ON','-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_BUILD_SERVER=ON','-DLLAMA_BUILD_UI=OFF','-DLLAMA_USE_PREBUILT_UI=OFF','-DLLAMA_BUILD_APP=OFF','-DLLAMA_OPENSSL=OFF','-DLLAMA_CONNECT=OFF','-DGGML_RPC=OFF','-DLLAMA_ALL_WARNINGS=OFF','-DGGML_OPENMP=OFF','-DCMAKE_C_COMPILER='+(binvc/'cl.exe').as_posix(),'-DCMAKE_CXX_COMPILER='+(binvc/'cl.exe').as_posix(),'-DCMAKE_CXX_FLAGS=/utf-8 /EHsc /bigobj','-DCMAKE_C_FLAGS=/utf-8','-DCMAKE_INSTALL_PREFIX='+(tmp/'ll-install').as_posix()]
 invoke('adaptive-configure',args)
def package():
 from adaptive_verify import verify
 out=base/'native/adaptive';out.mkdir(exist_ok=True)
 src=tmp/'ll-build/bin'
 # Pin the existing Vulkan plugin. Check runtime registration against the rebuilt host.
 if sha(STOCK/'ggml-vulkan.dll')!='2d881c1d4d36500855480ebf5624cd42e094f12da853340b01201a2d9a5a737a':
  raise RuntimeError('Stock Vulkan plugin changed. Review its ABI before packaging.')
 files=[src/(x+'.dll')for x in ['ggml','ggml-base','llama','llama-common','llama-server-impl','mtmd']]
 files+=[src/'llama-server.exe',STOCK/'ggml-vulkan.dll',src/'ggml-cpu.dll']
 expected={f.name for f in files}
 if any(f.name not in expected for f in out.iterdir() if f.suffix.lower() in {'.dll','.exe'}):
  raise RuntimeError('Unexpected binary in adaptive engine folder')
 for f in files:
  if not f.is_file() or f.is_symlink() or (out/f.name).is_symlink():raise RuntimeError(str(f))
  shutil.copy2(f,out/f.name)
 pins={f.name:sha(f) for f in files}
 verify(out,pins)
 save(out/'verified.json',pins)
 save(base/'reports/adaptive-build.json',{'source':LLAMA,'patch':sha(base/'sources/adaptive.patch'),'policy':sha(base/'sources/glimmer_adaptive.hpp'),'files':pins})
 print('packaged',len(files))
if __name__=='__main__':
 if sys.argv[1]=='prepare':patch();configure()
 elif sys.argv[1]=='build':invoke('adaptive-build',[ninja,'-C',tmp/'ll-build','-j',sys.argv[2]if len(sys.argv)>2 else '2','llama-server','ggml-cpu']);package()
 elif sys.argv[1]=='package':package()

