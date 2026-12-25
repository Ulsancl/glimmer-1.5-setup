"""Isolated Windows port of the Muse extension on matching Gufo API 0.3.117."""
from pathlib import Path
import sys,re,difflib
sys.path.insert(0,str(Path(__file__).parent.resolve()))
from build_env import *
def patch():
 extract()
 lib=ext/'src/muse_glimmer'
 shutil.copy2(base/'sources/windows_muse.hpp',lib/'windows_muse.hpp')
 z=zipfile.ZipFile(base/'sources/gufo-muse-0d2c869.zip')
 root=z.namelist()[0]
 changes=[]
 def original(n):return z.read(root+n).decode('utf8')
 def edit(n,s):
  old=original(n)
  changes.extend(difflib.unified_diff(old.splitlines(True),s.splitlines(True),fromfile='a/'+n,tofile='b/'+n))
  f=ext/n
  if f.read_text('utf8')!=s:f.write_text(s,'utf8',newline='\n')
 entry=json.loads(original('extension.json'))
 assert entry['version']=='0.5.0'
 entry['platforms']=['linux','windows']
 for name in ('gufo_muse_glimmer_hip','gufo_muse_glimmer_jlens_hip'):
  entry['targets'][name]['requires']=['hip']
 edit('extension.json',json.dumps(entry,ensure_ascii=False,indent=2)+'\n')
 name='src/muse_glimmer/tokenizer-rs/CMakeLists.txt'
 s=original(name).replace('release/libmuse_glimmer_tokenizer.a','release/muse_glimmer_tokenizer.lib')
 s=re.sub('CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=[^\\n]*','CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER=link.exe',s)
 s+='\nif(WIN32)\n target_link_libraries(muse_glimmer_hf_tokenizer INTERFACE ws2_32 ntdll userenv bcrypt advapi32 secur32)\nendif()\n'
 edit(name,s)
 name='src/muse_glimmer/tokenizer.cpp'
 edit(name,original(name).replace('localtime_r(&now, &local);','localtime_s(&local, &now);'))
 for name in ('reference_gguf.cpp','vision/mmproj_gguf.cpp','vision/weights.cpp','lens/pt_reader.cpp'):
  n='src/muse_glimmer/'+name
  s=original(n)
  for h in ('sys/mman.h','sys/stat.h','unistd.h','fcntl.h'):s=s.replace('#include <'+h+'>\n','')
  s='#include "muse_glimmer/windows_muse.hpp"\n'+s
  for a,b in [('::open(', '::MuseOpenWin('),('::stat(', '::MuseStatWin('),('::close(', '::_close('),('::fstat(', '::_fstat64('),('struct stat ', 'struct _stat64 '),('::pread(', '::MusePreadWin('),('static_cast<off_t>', 'static_cast<std::int64_t>'),('O_RDONLY | O_CLOEXEC','_O_RDONLY'),('S_ISREG(st.st_mode)','((st.st_mode & _S_IFMT) == _S_IFREG)'),('MAP_FAILED','nullptr'),('PROT_READ','0'),('MAP_SHARED','0'),('MAP_PRIVATE','0'),('::mmap(', '::MuseMapWin('),('munmap(', 'MuseUnmapWin(')]:s=s.replace(a,b)
  edit(n,'#if defined(_WIN32)\n'+s+'\n#else\n'+original(n)+'\n#endif\n')
 s=original('extension.cmake').replace('-ffp-contract=off','/clang:-ffp-contract=off')
 s=s.replace('-Xarch_device\n            -mllvm=', '/clang:-Xarch_device\n            /clang:-mllvm=')
 edit('extension.cmake',s)
 from gufo_fusion import add_candidate
 add_candidate(original, edit)
 (base/'sources/gufo-win.patch').write_text(''.join(changes),'utf8')
def configure():
 d=tmp/'gufo-build'
 args=[cmake,'-S',gufo,'-B',d,*flags(),
 f'-DCMAKE_TOOLCHAIN_FILE={(sdk/"vcpkg/scripts/buildsystems/vcpkg.cmake").as_posix()}',
 f'-DVCPKG_CHAINLOAD_TOOLCHAIN_FILE={(gufo/"cmake/toolchains/windows-therock.cmake").as_posix()}',
 '-DVCPKG_MANIFEST_INSTALL=OFF','-DVCPKG_TARGET_TRIPLET=x64-windows-release','-DVCPKG_HOST_TRIPLET=x64-windows-release',
 f'-DVCPKG_INSTALLED_DIR={prefix.as_posix()}',f'-DCMAKE_PREFIX_PATH={trip.as_posix()}',
 '-DENGINE_ENABLE_HIP=ON','-DCMAKE_HIP_ARCHITECTURES=gfx1151',f'-DCMAKE_HIP_COMPILER_ROCM_ROOT={kit.as_posix()}',
 f'-DCMAKE_HIP_FLAGS_INIT=/clang:--rocm-device-lib-path={(kit/"lib/llvm/amdgcn/bitcode").as_posix()}',
 f'-DGUFO_EXTENSION_DIRS={ext.as_posix()}','-DGUFO_EXTENSIONS=muse_glimmer',f'-DGUFO_REVISION={GUFO}',f'-DGUFO_EXTENSION_DIR_REVISIONS={MUSE}',
 '-DBUILD_TESTING=OFF','-DGUFO_BUILD_TOOLS=OFF','-DMUSE_GLIMMER_IMAGE_INPUT=OFF','-DMUSE_GLIMMER_GGUF_IMAGE_INPUT=OFF',
 '-DCMAKE_INSTALL_PREFIX='+(tmp/'out').as_posix()]
 invoke('gufo-configure',args)
if __name__=='__main__':
 if sys.argv[1]=='prepare':patch();configure()
 elif sys.argv[1]=='configure':configure()
 elif sys.argv[1]=='build':invoke('gufo-build',[ninja,'-C',tmp/'gufo-build','-k','12','-j',sys.argv[2]if len(sys.argv)>2 else '2','gufo'])

