"""Offline checks for the adaptive build. No model, server or network required."""
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_env import base, binvc, invoke, ll, read, save, sha, tmp


TEST = r'''
#include "glimmer_adaptive.hpp"
#include <cassert>
#include <cstdio>
int main() {
    glimmer_window w;
    auto round = [&](int sent, int accepted) {
        w.offered = sent;
        w.accept(accepted);
        assert(w.offered == 0);
    };
    w.reset(15);
    assert(w.next(-1, 0) == 7);
    round(7, 6); round(7, 7);
    assert(w.width == 11);
    round(11, 9); round(11, 10);
    assert(w.width == 15);
    for (int next : {11, 7, 4, 3}) {
        round(w.width, 0); round(w.width, 1);
        assert(w.width == next);
    }
    while (w.rounds < 15) round(3, 1);
    assert(w.next(6, 0) == 6 && w.next(-1, 0) == 15);
    round(15, 6);
    assert(w.width == 7);
    round(3, 3); round(3, 3);
    assert(w.width == 7);
    int r = w.rounds;
    round(7, 8); round(0, 0);
    assert(r == w.rounds);
    unsigned checked = 0;
    for (int bound=1; bound<=15; ++bound) {
        w.reset(bound);
        assert(w.rounds == 0 && w.good == 0 && w.poor == 0 && w.offered == 0);
        for (int i=0; i<128; ++i) {
            for (int cap=-1; cap<=16; ++cap) {
                for (int minimum=0; minimum<=bound; ++minimum) {
                    int n=w.next(cap,minimum);
                    int limit=cap>0 ? std::min(cap, bound) : bound;
                    assert(n>0 && n<=limit && n>=std::min(minimum,limit));
                    ++checked;
                }
            }
            int sent=w.next(0,0);
            round(sent, (i/4)%2 ? sent : 0);
        }
    }
    std::printf("%u bounded cases passed; ramps, probes, clipping, reset and stale feedback passed\n",checked);
}
'''


def check_policy():
    build = tmp / 'll-build'
    source = build / 'adaptive-test.cpp'
    exe = build / 'adaptive-test.exe'
    source.write_text(TEST, encoding='utf8')
    invoke('adaptive-policy-compile', [binvc/'cl.exe', '/nologo', '/std:c++17', '/EHsc',
            '/W4', '/WX', '/I'+str(ll/'common'), source, '/Fe:'+str(exe)], wrkdir=build)
    invoke('adaptive-policy', [exe], wrkdir=build)
    return (base/'logs/adaptive-policy.log').read_text('utf8').strip()


def verify(home, pins):
    if not pins or any(Path(k).name!=k or sha(home/k)!=v for k,v in pins.items()):
        raise RuntimeError('Inconsistent adaptive package')
    if sha(base/'sources/glimmer_adaptive.hpp')!=sha(ll/'common/glimmer_adaptive.hpp'):
        raise RuntimeError('Run prepare and build before packaging the updated policy')
    policy = check_policy()
    # --list-devices exits while parsing arguments. No model paths are supplied.
    flags = ['--offline','--no-ui','--spec-type','draft-dflash2','--spec-draft-n-max','15',
             '--spec-draft-p-min','0','-np','1','--list-devices']
    clean = {k:v for k,v in os.environ.items() if not k.upper().startswith(('LLAMA_', 'GGML_'))}
    clean['PATH'] = str(home)+os.pathsep+str(Path(os.environ['SystemRoot'])/'System32')
    result = subprocess.run([home/'llama-server.exe', *flags], env=clean, cwd=home, timeout=60,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW)
    (base/'logs/adaptive-devices.log').write_bytes(result.stdout)
    lines = result.stdout.decode('utf8', errors='replace').splitlines()
    devices = [s.strip() for s in lines if s.strip().startswith('Vulkan0:')]
    if result.returncode or not devices:
        raise RuntimeError(f'Vulkan device check failed ({result.returncode}). See logs/adaptive-devices.log')
    report = dict(policy=policy, devices=devices, args=flags, files=pins, inference_tested=False)
    save(base/'reports/adaptive-verify.json', report)
    print(policy, *devices, sep='\n')


if __name__=='__main__':
    home = base/'native/adaptive'
    verify(home, read(home/'verified.json'))
