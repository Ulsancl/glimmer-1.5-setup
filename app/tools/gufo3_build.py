"""Read Gufo2 build inputs, compile five changed units and link in a new location."""
import sys,difflib,concurrent.futures
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gufo2_build as previous
from build_env import *
from gufo3_kernels import changes
from gufo_package import require,imports

work=tmp/'g3'
source=work/'muse'
build=work/'build'
runtime=base/'native/gufo3/runtime'
prior=previous.build
archive=r'extensions\build\muse_glimmer\build\gufo_muse_glimmer_hip.lib'

def prepare():
    assert (previous.source/'glimmer-revision.txt').read_text('utf8')==MUSE
    build.mkdir(exist_ok=True,parents=True)
    if not source.exists():shutil.copytree(previous.source,source)
    delta=[];units=[]
    def readfile(name):
        return (previous.source/'src/muse_glimmer'/name).read_text('utf8')
    def edit(name,text):
        path='src/muse_glimmer/'+name
        old=readfile(name)if(previous.source/path).exists()else''
        delta.extend(difflib.unified_diff(old.splitlines(True),text.splitlines(True),
            fromfile='a/'+path if old else '/dev/null',tofile='b/'+path))
        target=source/path
        if not target.exists()or target.read_text('utf8')!=text:
            target.write_text(text,'utf8',newline='\n')
        if name.endswith(('.cpp','.hip')):units.append(name)
    changes(readfile,edit)
    (base/'sources/gufo3-win.patch').write_text(''.join(delta),'utf8',newline='\n')
    return units

def compile_units(units):
    spec=read(prior/'compile_commands.json')
    def run(name):
        item=next(r for r in spec if r['file'].endswith('/src/muse_glimmer/'+name))
        hip=name.endswith('.hip')
        cmd=item['command'].split(' -o 'if hip else ' /Fo')[0].replace(str(previous.source),str(source))
        path=build/(Path(name).name+'.obj')
        if path.exists() and min(path.stat().st_size,1) and path.stat().st_mtime_ns>max(
                (source/'src/muse_glimmer'/n).stat().st_mtime_ns for n in [name,'gguf/hybrid.hpp']):return
        args=cmd.split()+(['-o',path]if hip else ['/Fo'+str(path)])+['-c','--',source/'src/muse_glimmer'/name]
        invoke('gufo3-'+Path(name).name,args,build)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2)as pool:list(pool.map(run,units))

def link(units):
    rules=(prior/'build.ninja').read_text('utf8')
    def objs(rule):
        return [x for x in rules.split('build '+rule+':')[1].splitlines()[0].split() if x.endswith('.obj')]
    files=objs(archive)
    replacement={Path(x).name+'.obj':build/(Path(x).name+'.obj')for x in units}
    unchanged=[prior/x for x in files if Path(x).name not in replacement]
    assert len(unchanged)+len(replacement)==len(files)
    manifest=build/'library.rsp'
    manifest.write_text('\n'.join(str(f)for f in [*unchanged,*replacement.values()]),'ascii')
    lib=build/'gufo3.lib'
    invoke('gufo3-archive',[kit/'lib/llvm/bin/llvm-lib.exe','/nologo','/machine:x64','/out:'+str(lib),'@'+str(manifest)],build)
    part=rules.split('build gufo.exe gufo.lib:')[1].split('\n\n')[0]
    flags=part.split('LINK_FLAGS = ')[1].splitlines()[0].split()
    dependencies=part.split('LINK_LIBRARIES = ')[1].splitlines()[0].split()
    assert archive in dependencies
    libs=[]
    for f in dependencies:
        if f==archive:libs.append(str(lib));continue
        libs.append(str(prior/f) if(prior/f).is_file()else f)
    exe=build/'gufo.exe'
    rsp=build/'link.rsp'
    rsp.write_text('\n'.join([*(str(prior/x)for x in objs('gufo.exe gufo.lib')),*flags,*libs]),'ascii')
    invoke('gufo3-link',[kit/'lib/llvm/bin/lld-link.exe','/nologo','/out:'+str(exe),'/implib:gufo.lib',
                        '/version:0.0','/manifest:embed','@'+str(rsp)],build)

def stage():
    # Keep the first and second packages immutable.
    before=read(base/'native/gufo2/runtime/verified.json')
    for name,hashcode in before.items():require(sha(base/'native/gufo2/runtime'/name)==hashcode,name)
    runtime.mkdir(exist_ok=True,parents=True)
    require(imports(build/'gufo.exe')==imports(previous.home/'gufo.exe'),'PE dependencies changed')
    pins={}
    for name,hashcode in before.items():
        require(Path(name).name==name and not (runtime/name).is_symlink(),name)
        f=(build if name=='gufo.exe'else previous.home)/name
        pins[name]=sha(f)
        if not (runtime/name).exists()or sha(runtime/name)!=pins[name]:
            shutil.copy2(f,runtime/name)
        require(sha(runtime/name)==pins[name],name)
    runenv={'SystemRoot':os.environ['SystemRoot'],'PATH':str(Path(os.environ['SystemRoot'])/'System32'),
            'TEMP':str(work),'TMP':str(work),'USERPROFILE':str(Path.home())}
    for flag in ('--version','--help'):
        proc=subprocess.run([runtime/'gufo.exe',flag],cwd=work,env=runenv,capture_output=True,timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW)
        (base/'logs'/('gufo3-'+flag[2:]+'.log')).write_bytes(proc.stdout+proc.stderr)
        require(proc.returncode==0,flag)
    require([n for n,v in pins.items()if v!=before[n]]==['gufo.exe'],'Runtime changed')
    save(runtime/'verified.json',pins)
    print('Verified',len(pins),'files',pins['gufo.exe'])
    save(base/'reports/gufo3-artifact.json',dict(host=GUFO,extension=MUSE,prior=before['gufo.exe'],
         executable=pins['gufo.exe'],patch=sha(base/'sources/gufo3-win.patch'),dependencies_verified=True,
         actual_gpu_execution=False))

if __name__=='__main__':
    if sys.argv[1]=='build':
        units=prepare()
        compile_units(units)
        link(units)
    elif sys.argv[1]=='stage':stage()
