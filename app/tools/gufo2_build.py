"""Isolated Gufo2 experimental build. No inference or device tests."""
import sys, difflib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gufo_port as port
import gufo_package as package
from build_env import *

work=tmp/'g2'
source=work/'muse'
build=work/'gufo-build'
home=base/'native/gufo2/runtime'

def invoke2(label,args,*pos,**kw):
    return invoke(label.replace('gufo-','gufo2-'),args,*pos,**kw)

def prepare():
    assert (ext/'glimmer-revision.txt').read_text('utf8')==MUSE
    work.mkdir(exist_ok=True)
    if not source.exists():
        shutil.copytree(ext,source)
    assert (source/'glimmer-revision.txt').read_text('utf8')==MUSE

def configure():
    port.tmp=work
    port.ext=source
    port.invoke=invoke2
    port.configure()

def patch():
    from gufo2_kernels import candidate
    changes=[]
    def readfile(name):
        return (ext/'src/muse_glimmer'/name).read_text('utf8')
    def writefile(name,text):
        path='src/muse_glimmer/'+name
        old=readfile(name) if (ext/path).exists()else ''
        changes.extend(difflib.unified_diff(old.splitlines(True),text.splitlines(True),
                       fromfile='a/'+path if old else '/dev/null',tofile='b/'+path))
        target=source/path
        if not target.exists() or target.read_text('utf8')!=text:
            target.write_text(text,'utf8',newline='\n')
    candidate(readfile,writefile)
    (base/'sources/gufo2-win.patch').write_text(''.join(changes),'utf8',newline='\n')

def stage():
    # Reuse the exact Gufo1 runtime libraries after checking both PE graphs.
    existing=base/'native/gufo'
    old=read(existing/'verified.json')
    new=build/'gufo.exe'
    require=package.require
    require(new.is_file() and package.imports(new)==package.imports(existing/'gufo.exe'),'Changed PE dependencies')
    dest=home
    dest.mkdir(exist_ok=True)
    pins={}
    for name,digest in old.items():
        f=existing/name
        require(Path(name).name==name and sha(f)==digest and not f.is_symlink(),name)
        if name=='gufo.exe':f=new
        out=dest/name
        require(not out.is_symlink(),name)
        if not out.exists() or sha(out)!=sha(f):shutil.copy2(f,out)
        pins[name]=sha(f)
    require(all(sha(dest/n)==pin for n,pin in pins.items()),'Runtime checksum mismatch')
    env2={'SystemRoot':os.environ['SystemRoot'],'PATH':str(Path(os.environ['SystemRoot'])/'System32'),
          'TEMP':str(work),'TMP':str(work),'USERPROFILE':str(Path.home())}
    for flag in ('--version','--help'):
        result=subprocess.run([dest/'gufo.exe',flag],cwd=work,env=env2,
                               capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        (base/'logs'/('gufo2-'+flag[2:]+'.log')).write_bytes(result.stdout+result.stderr)
        require(result.returncode==0,flag)
    save(dest/'verified.json',pins)
    print('Verified',len(pins),'files',pins['gufo.exe'])

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='prepare':
        prepare()
        configure()
    elif mode=='patch':
        patch()
        configure()
    elif mode in ('core','build'):
        targets=['gufo_serve_launch','gufo_llm_cli','muse_glimmer_hf_tokenizer_build']if mode=='core' else ['gufo']
        invoke2('gufo-'+mode,[ninja,'-C',build,'-k','8','-j',sys.argv[2]if len(sys.argv)>2 else '2',*targets])
    elif mode=='stage':
        stage()
