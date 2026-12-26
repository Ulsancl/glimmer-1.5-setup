"""Isolated compiler environment. No system, SDK or other project state changes."""
import os,sys,json,subprocess,tempfile,time,zipfile,shutil,hashlib,stat
from pathlib import Path
base=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(base))
from glimmer import sha,save,read,REF,ROOT,STOCK
sdkbase=Path(os.environ.get('GLIMMER_BUILD_ROOT') or base/'build-sdk')
if not sdkbase.is_absolute() or not (sdkbase/'gufo-native/therock').is_dir():
 raise RuntimeError('GLIMMER_BUILD_ROOT에 gufo-native/therock 및 segmented/toolchain이 있는 로컬 빌드 폴더를 지정하세요.')
sdk=sdkbase/'gufo-native'
kit=sdk/'therock'
cw=sdkbase/'segmented/toolchain'
vc=next((cw/'VC/Tools/MSVC').iterdir())
inc=next((cw/'c/Include').iterdir())
binvc=vc/'bin/Hostx64/x64'
sdkbin=sdk/'sdk-tools/bin/10.0.26100.0/x64'
cmake=sdk/'cmake45/cmake/data/bin/cmake.exe'
ninja=sdk/'cmake-tools/bin/ninja.exe'
prefix=sdkbase/'gufo-vcpkg/abi'
trip=prefix/'x64-windows-release'
LLAMA='53e4a1aa6f88a40e9046d23f43b28e9d6c32b8ee'
GUFO='e9410e0c75839786e7c9e194cc5f345b473b94ec'
MUSE='0d2c869a340f5b42c1cb808a8da3defaa659b69a'
llroot=REF/'src'/('llama.cpp-'+LLAMA)
def scratch():
 p=base/'config'/'compiler.json'
 if not p.exists():
  f=Path(tempfile.mkdtemp(prefix='Glimmer15-local-'))
  (f/'glimmer-owner.txt').write_text(str(base),'utf8')
  save(p,dict(tmp=str(f)))
 f=Path(read(p)['tmp'])
 assert f.is_absolute()and f.resolve().parent==Path(tempfile.gettempdir()).resolve() and f.name.startswith('Glimmer15-local-') and not f.is_symlink()and not f.is_junction()
 assert (f/'glimmer-owner.txt').read_text('utf8')==str(base)
 return f
tmp=scratch()
ext=tmp/'muse';gufo=tmp/'gufo';ll=tmp/'llama'
def env():
 d=dict(os.environ)
 for k in list(d):
  if k.upper().startswith(('NANO_', 'M5_LAB', 'CMAKE_', 'CARGO_','RUSTFLAGS','LLAMA_','GGML_','GUFO_','VCPKG_')):d.pop(k)
 d.update(INCLUDE=';'.join(map(str,[vc/'include',*(inc/k for k in ('ucrt','shared','um','winrt'))])),
 LIB=';'.join(map(str,[vc/'lib/x64',cw/'c/ucrt/x64',cw/'c/um/x64'])),
 PATH=';'.join(map(str,[binvc,sdkbin,trip/'bin',trip/'tools/pkgconf',kit/'lib/llvm/bin',kit/'bin',sdk/'rust/bin',cmake.parent,ninja.parent,Path(sys.executable).parent]))+';'+d['PATH'],
 VCToolsInstallDir=str(vc)+os.sep,WindowsSdkDir=str(cw/'c')+os.sep,WindowsSDKVersion=inc.name+os.sep,
 HIP_PATH=str(kit),ROCM_PATH=str(kit),CARGO_HOME=str(tmp/'cargo'),CMAKE_GENERATOR='Ninja',CARGO_BUILD_JOBS='2',CARGO_NET_OFFLINE='true',
 HIP_DEVICE_LIB_PATH=str(kit/'lib/llvm/amdgcn/bitcode'),XILINX_XRT=str(sdk/'xrt/xrt_sdk/xrt'),
 VCPKG_ROOT=str(sdk/'vcpkg'),VCPKG_DISABLE_METRICS='1',PKG_CONFIG_PATH=str(trip/'lib/pkgconfig'),CMAKE_BUILD_PARALLEL_LEVEL='2',
 PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',TEMP=str(tmp),TMP=str(tmp),CCACHE_DISABLE='1')
 return d
def invoke(label,args,wrkdir=tmp,timeout=4800):
 path=base/'logs'/(label+'.log')
 with path.open('wb')as h:
  p=subprocess.run(list(map(str,args)),cwd=wrkdir,env=env(),creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,stdin=subprocess.DEVNULL,stdout=h,stderr=h,timeout=timeout)
 if p.returncode:
  print(path.name,'failed',p.returncode)
  print('\n'.join(path.read_text('utf8',errors='replace').splitlines()[-13:])[-1250:])
  raise SystemExit(p.returncode)
 print(path.name,'ok',time.strftime('%T'),flush=True)
def unpack(file,digest,rev,dest):
 zpath=base/'sources'/file
 assert sha(zpath)==digest
 if dest.exists():
  assert (dest/'glimmer-revision.txt').read_text('utf8')==rev;return
 with zipfile.ZipFile(zpath)as z:
  root=z.namelist()[0];assert root.endswith(rev+'/')and sum(x.file_size for x in z.infolist())<500*1024*1024
  dest.mkdir()
  for x in z.infolist():
   assert x.filename.startswith(root)
   name=x.filename[len(root):]
   if not name or x.is_dir() or stat.S_ISLNK(x.external_attr>>16):continue
   assert not set(Path(name).parts)&{'..','.git'}and not ':'in name
   dst=dest/name
   assert dst.resolve().is_relative_to(dest.resolve())
   dst.parent.mkdir(exist_ok=True,parents=True)
   with dst.open('xb')as f:f.write(z.read(x))
  (dest/'glimmer-revision.txt').write_text(rev,'utf8')
def extract():
 unpack('gufo-e9410e0c.zip','9b683f37ab8c85ae2aee2b7b738bd8b41aa4c35f0c1f034bc86f52351074a8ec',GUFO,gufo)
 unpack('gufo-muse-0d2c869.zip','d86c9bdd40d0c265a4b1b69a966e14d92c6afb6a28e8aec78b2dd2734bcc8ed6',MUSE,ext)
def copyll():
 if not ll.exists():
  shutil.copytree(llroot,ll,ignore=shutil.ignore_patterns('.git','__pycache__','*.gguf','*.pyc','*.ggml','node_modules','build'))
  (ll/'glimmer-revision.txt').write_text(LLAMA,'utf8')
 assert (ll/'glimmer-revision.txt').read_text('utf8')==LLAMA
 archive=base/'sources/llama-53e4a1.zip'
 if not (ll/'vendor/CMakeLists.txt').is_file():
  assert sha(archive)=='362edff6bf0ac59208083b2d6dcd6d0dc6027a6deb75e7923d98907eebcb95e5'
  with zipfile.ZipFile(archive)as z:
   prefix='llama.cpp-'+LLAMA+'/'
   for item in z.infolist():
    if item.is_dir()or not item.filename.startswith(prefix+'vendor/'):continue
    to=ll/item.filename[len(prefix):]
    assert to.resolve().is_relative_to((ll/'vendor').resolve())and not stat.S_ISLNK(item.external_attr>>16)
    to.parent.mkdir(parents=True,exist_ok=True)
    to.write_bytes(z.read(item))
 for f in llroot.rglob('build-*'):
  to=ll/f.relative_to(llroot)
  if f.is_file() and not to.exists() and not f.is_symlink():to.parent.mkdir(exist_ok=True,parents=True);shutil.copy2(f,to)
def flags():
 return ['-G','Ninja',f'-DCMAKE_MAKE_PROGRAM={ninja.as_posix()}',f'-DCMAKE_MT={(sdkbin/"mt.exe").as_posix()}',f'-DCMAKE_RC_COMPILER={(sdkbin/"rc.exe").as_posix()}','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_EXPORT_COMPILE_COMMANDS=ON','-DCMAKE_POLICY_DEFAULT_CMP0141=NEW','-DCMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded','-DFETCHCONTENT_FULLY_DISCONNECTED=ON','-DCMAKE_EXPORT_NO_PACKAGE_REGISTRY=ON']
if __name__=='__main__':
 print(tmp)
 for x in [cmake,ninja,binvc/'cl.exe',sdkbin/'rc.exe',kit/'lib/llvm/bin/clang-cl.exe']:assert x.exists(),x
 extract()
 copyll()
 print('Source prepared.')

