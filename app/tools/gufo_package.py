"""Verify local GGUF headers and stage the Gufo-Muse Windows runtime, without loading a model."""
from pathlib import Path
from collections import Counter
import re, struct, sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_env import *
from glimmer import BF, DRAFT_K, PROFILES

HOME = base / 'native/gufo'
TOKENIZER = ROOT / 'Muse-Glimmer-1.5-30B-Uncensored'
TOKEN_PINS = {
    'tokenizer.json': 'c9dbee66967b58f31a7c27f723c3760da3526ccd0427578e8905b0abb0031c4d',
    'tokenizer_config.json': '69a5398d64dd4b539c8dda2cd66a36397950241d6846acd3e24c75ef3586137f',
}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def header(path, locations=None):
    """Read little-endian GGUFv3 metadata and tensor descriptors only."""
    with path.open('rb', buffering=1024*1024) as stream:
        def get(fmt):
            return struct.unpack('<'+fmt, stream.read(struct.calcsize('<'+fmt)))[0]
        def string():
            size = get('Q')
            require(size <= 128*1024**2, 'GGUF string too large')
            return stream.read(size).decode()
        def value(kind, keep, count=1):
            if kind == 9:
                elem, size = get('I'), get('Q')
                require(elem != 9 and size <= 10000000 and count == 1, 'Invalid GGUF array')
                return value(elem, keep, size)
            if kind == 8:
                if not keep:
                    for _ in range(count):
                        stream.seek(get('Q'), 1)
                    return
                return string() if count == 1 else [string() for _ in range(count)]
            fmt = 'BbHhIif?xxQqd'[kind]
            if not keep:
                stream.seek(struct.calcsize('<'+fmt)*count, 1)
                return
            return get(fmt) if count == 1 else [get(fmt) for _ in range(count)]
        require(stream.read(4)==b'GGUF' and get('I')==3, path.name)
        n, m = get('Q'), get('Q')
        require(0 < n < 100000 and 0 < m < 3000, 'Invalid GGUF sizes')
        meta, tensors = {}, {}
        for _ in range(m):
            k = string()
            kind = get('I')
            if locations is not None and k=='general.file_type':
                require(kind==4,'Expected uint32 file type')
                locations[k]=stream.tell()
            meta[k] = value(kind, k != 'tokenizer.ggml.merges')
        for _ in range(n):
            name, rank = string(), get('I')
            require(name not in tensors and 1 <= rank <= 4, name)
            dims = [get('Q') for _ in range(rank)]
            if locations is not None:
                locations[name]=stream.tell()
            tensors[name] = (dims, get('I'), get('Q'))
        align = meta.get('general.alignment', 32)
        offset = (stream.tell()+align-1)//align*align
        if locations is not None:
            locations['payload']=offset
        require(path.stat().st_size > offset+max(t[2] for t in tensors.values()), path.name)
        return meta, tensors

def validate():
    for name, pin in TOKEN_PINS.items():
        require(sha(TOKENIZER/name) == pin, name)
    raw = read(TOKENIZER/'tokenizer.json')
    require(raw['decoder']['type']=='ByteLevel', 'Tokenizer decoder')
    ids = {i:s for s,i in raw['model']['vocab'].items()}
    ids.update({t['id']:t['content'] for t in raw['added_tokens']})
    require(len(ids)==202048 and max(ids)==202047, 'Vocabulary size')
    cfg = read(TOKENIZER/'tokenizer_config.json')
    for key, i in [('bos_token',200000), ('eos_token',200001), ('pad_token',200018)]:
        require(cfg[key]==ids[i], key)
    for i,t in cfg.get('added_tokens_decoder',{}).items():
        require(t['content']==ids[int(i)], 'Added token '+i)
    reports, shapes = {}, None
    for path in [*PROFILES.values(),DRAFT_K]:
        if not path.exists() and path not in (BF,DRAFT_K):
            continue
        m, t = header(path)
        tokens = m['tokenizer.ggml.tokens']
        diff = [i for i,s in enumerate(tokens) if ids.get(i)!=s]
        require(len(tokens)==len(ids) and not diff, (path.name,len(tokens),len(diff),diff[:10]))
        for k,i in [('bos',200000),('eos',200001),('eot',200008),('padding',200018)]:
            require(m['tokenizer.ggml.'+k+'_token_id']==i,k)
        result = {'vocab_ids_equal':len(tokens),'types':dict(Counter(v[1] for v in t.values()))}
        if path == DRAFT_K:
            require(m['general.architecture']=='dflash' and len(t)==81, 'DFlash2 architecture')
            for k,v in {'target_layers':[2,14,26,38,50],'block_count':5,'embedding_length':6656,
                        'block_size':16,'conv_kernel_size':2,'conv_group_size':16,
                        'selector_top_k':16,'selector_rank':256}.items():
                require(m['dflash.'+k]==v,k)
            require(m['tokenizer.ggml.mask_token_id']==201818 and t['fc.weight'][0]==[33280,6656], 'Draft projection')
        else:
            require(m['general.architecture']=='muse-glimmer' and len(t)==731, 'Target architecture')
            require(m['tokenizer.chat_template'] and m['muse-glimmer.context_length']==1048576, 'Target template or context')
            dims = {k:v[0] for k,v in t.items()}
            if path==BF:
                shapes = dims
            else:
                # Mirrors gguf_files.cpp: GGML may pad each tensor to rank 4.
                for name, axes in dims.items():
                    if len(axes)==4:
                        while len(axes)>len(shapes[name]) and axes[-1]==1:
                            axes.pop()
            require(dims==shapes and dims['token_embd.weight']==dims['output.weight']==[6656,202048], 'Target shapes')
            if path!=BF:
                for k,(d,kind,_) in t.items():
                    require(kind in ({0} if len(d)==1 else {8,12,13,14}), (k,kind))
            result.update(embedding=t['token_embd.weight'][1], output=t['output.weight'][1])
        reports[path.name] = result
    save(base/'reports/gufo-headers.json',reports)
    print(reports)

def test_tokenizer(root):
    """Exercise the actual offline Rust build using the GGUF's own chat template."""
    import ctypes as c
    libpath = tmp/'gufo-build/extensions/build/muse_glimmer/build/tokenizer-rs/cargo/release/muse_glimmer_tokenizer.dll'
    lib = c.CDLL(str(libpath))
    class Buffer(c.Structure):
        _fields_ = [('data',c.c_void_p),('length',c.c_size_t),('capacity',c.c_size_t)]
        def text(self):
            return c.string_at(self.data,self.length).decode()
    def bind(name,ret,*args):
        f = getattr(lib,'muse_glimmer_'+name)
        f.argtypes, f.restype = args,ret
        return f
    P, S, U, B, C = c.c_void_p, c.c_size_t, c.c_uint32, c.POINTER(Buffer), c.c_char_p
    begin = bind('tokenizer_open_gguf',P,C,S,C,S,U,c.POINTER(U),S,B)
    render = bind('tokenizer_render',c.c_int,P,C,S,B,B)
    close = bind('tokenizer_close',None,P)
    release = bind('bytes_free',None,Buffer)
    vocab = bind('tokenizer_vocab_size',U,P)
    error = Buffer()
    path = str(root).encode()
    template = header(BF)[0]['tokenizer.chat_template'].encode()
    handle = begin(path,len(path),template,len(template),200000,(U*2)(200001,200008),2,error)
    try:
        require(handle and vocab(handle)==202048, error.text())
        for effort in ('low','medium','high','xhigh'):
            text = '한국어 확인 – 17+29'
            request = json.dumps(dict(messages=[dict(role='user',content=text)],
                                      reasoning_effort=effort,add_generation_prompt=True)).encode()
            output = Buffer()
            try:
                require(render(handle,request,len(request),output,error)==0,error.text())
                require(text in output.text(),effort)
            finally:
                release(output)
    finally:
        release(error)
        close(handle)
    print('Tokenizer vocabulary and four Korean chat templates passed')

def imports(path):
    with path.open('rb') as f:
        require(f.read(2)==b'MZ',path.name)
        f.seek(0x3c)
        f.seek(int.from_bytes(f.read(4),'little'))
        require(f.read(6)==b'PE\0\0\x64\x86', 'Expected x64 image '+path.name)
    raw = subprocess.check_output([binvc/'dumpbin.exe','/dependents',path],env=env(),
                                   creationflags=subprocess.CREATE_NO_WINDOW)
    text = raw.decode('ascii','replace').replace('\r','')
    deps = set(re.findall(r'(?im)^ +([a-z0-9_.+-]+\.dll) *$',text.lower()))
    if 'xrt_coreutil.dll' in deps:
        require('delay load' in text.lower().split('xrt_coreutil.dll')[0], 'XRT must be delay-loaded')
        deps.remove('xrt_coreutil.dll')
    return deps

def files():
    # Runtime discovery follows the pinned TheRock SDK and Gufo vcpkg prefix.
    # The NPU driver stays delay-loaded. No GPU driver files are bundled.
    queue = [tmp/'gufo-build/gufo.exe',kit/'bin/amd_comgr.dll',kit/'bin/hiprtc0716.dll',
             kit/'bin/hiprtc-builtins0716.dll']
    staged = {}
    graph = {}
    while queue:
        path = queue.pop()
        if path.name.lower() in staged:
            continue
        require(path.is_file() and not path.is_symlink(),path)
        staged[path.name.lower()] = path
        deps = imports(path)
        graph[path.name] = sorted(deps)
        for dep in sorted(deps):
            if dep.startswith(('api-ms-win-', 'ext-ms-win-')):
                continue
            folders = [kit/'bin',trip/'bin']
            if dep.startswith(('msvcp140','vcruntime140','libomp140','concrt140')):
                folders.append(sdk/'runtime')
            candidate = next((p/dep for p in folders if (p/dep).is_file()),None)
            if candidate:
                queue.append(candidate)
            else:
                require((Path(os.environ['SystemRoot'])/'System32'/dep).is_file(), 'Missing '+dep)
    require({'hipblas.dll','libhipblaslt.dll','rocblas.dll','amdhip64_7.dll','rocm_kpack.dll'}.issubset(staged),
            'Missing Muse HIP libraries')
    require((kit/'.kpack/blas_lib_gfx1151.kpack').is_file(), 'Missing gfx1151 BLAS package')
    for part in ('rocblas','hipblaslt'):
        require((kit/'bin'/part/'library').is_dir(), part)
    save(base/'reports/gufo-imports.json',graph)
    licenses = [gufo/'LICENSE',ext/'LICENSE',ext/'third_party/gufo-qwen-kernels/LICENSE',
                gufo/'THIRD_PARTY_NOTICES.md',ext/'THIRD_PARTY_NOTICES.md',
                *(gufo/'licenses'/x for x in ('hip.txt','hipblas.txt','hipblaslt.txt',
                    'libopus.txt','icu.txt','rocblas.txt','rust.txt','llvm-openmp.txt'))]
    notices = tmp/'gufo-build/gufo-muse-licenses.txt'
    notices.write_bytes(b'\n\n'.join(str(file.relative_to(tmp)).encode()+b'\n\n'+file.read_bytes() for file in licenses))
    return [*staged.values(),*(TOKENIZER/name for name in TOKEN_PINS),notices]

def package():
    validate()
    HOME.mkdir(exist_ok=True)
    pins = {}
    for source in files():
        destination = HOME/source.name
        require(not destination.is_symlink(), destination)
        digest = sha(source)
        if not destination.is_file() or sha(destination)!=digest:
            shutil.copy2(source,destination)
        require(sha(destination)==digest,destination)
        pins[source.name] = digest
    for f in HOME.iterdir():
        require(f.name in pins or f.name=='verified.json', 'Unexpected runtime file '+f.name)
    test_tokenizer(HOME)
    runenv = {k:os.environ[k] for k in ('SystemRoot','TEMP','TMP','USERPROFILE')}
    runenv['PATH'] = str(Path(runenv['SystemRoot'])/'System32')+';'+runenv['SystemRoot']
    for flags in (['--version'],['--help'],['serve','llm','--help']):
        p = subprocess.run([HOME/'gufo.exe',*flags],cwd=base,env=runenv,timeout=35,capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        output = p.stdout+p.stderr
        (base/'logs'/('gufo-'+'-'.join(f.lstrip('-') for f in flags)+'.log')).write_bytes(output)
        require(p.returncode==0, (flags,p.returncode))
        if flags[0]=='serve':
            for opt in ('muse-tokenizer','muse-draft-max','muse-draft-adaptive','muse-dflash','muse-ctx'):
                require(('--'+opt).encode() in output, 'Missing CLI option '+opt)
    save(HOME/'verified.json',pins)
    require(all(sha(HOME/name)==pin for name,pin in read(HOME/'verified.json').items()),'Identity check')
    print(len(pins),'files verified')

if __name__=='__main__':
    if sys.argv[1:] == ['package']:
        package()
    elif sys.argv[1:] == ['tokenizer']:
        test_tokenizer(TOKENIZER)
    else:
        validate()
