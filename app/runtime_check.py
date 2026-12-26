"""Read-only checks for portable Glimmer Windows runtimes. Never invoke an engine."""
import json
import os
from pathlib import Path
import re


def regular(p):
    try:
        return p.is_file() and not p.is_symlink() and p.stat().st_size > 0
    except OSError:
        return False


def rock_missing(root):
    missing = []
    if not regular(root / '.kpack/blas_lib_gfx1151.kpack'):
        missing.append('.kpack/blas_lib_gfx1151.kpack')
    for library in ('rocblas', 'hipblaslt'):
        d = root / 'bin' / library / 'library'
        # Some Windows kits keep per-device tensors one level below library/.
        def contains_data(folder):
            return (folder.is_dir() and not folder.is_symlink()
                    and not getattr(folder, 'is_junction', lambda: False)()
                    and any(regular(f) for f in folder.iterdir()))
        if (d.is_symlink() or getattr(d, 'is_junction', lambda: False)()
                or not (contains_data(d) or contains_data(d / 'gfx1151'))):
            missing.append('bin/' + library + '/library')
    return missing


def rock(base, env=None):
    """Prefer the install-local kit. An explicit local SDK can replace missing device data."""
    env = os.environ if env is None else env
    locations = [base / 'native' / 'therock']
    if env.get('GLIMMER_THEROCK'):
        path = Path(env['GLIMMER_THEROCK'])
        if path.is_absolute() and not str(path).startswith(('\\\\', '//')) and ';' not in str(path):
            locations.append(path)
    for root in locations:
        if not root.is_symlink() and not rock_missing(root):
            return root
    raise RuntimeError('TheRock gfx1151 장치 데이터 누락 · ' + ', '.join(rock_missing(locations[0])) +
                       ' · native/therock 또는 GLIMMER_THEROCK의 로컬 설치를 확인하세요.')


def runtime_home(base, stock, cfg):
    engine = cfg['engine']
    if engine == 'stock':
        return stock
    if engine == 'gufo2' and cfg['ctx'] > 32768:
        return base / 'native/gufo2-long/runtime'
    if engine in ('gufo2', 'gufo3'):
        return base / 'native' / engine / 'runtime'
    return base / 'native' / engine


def profile_issues(cfg, base, stock, weights, drafts, *, portable=False):
    home = runtime_home(base, stock, cfg)
    gufo = cfg['engine'] in ('gufo', 'gufo2', 'gufo3', 'franz')
    exe = 'gufo.exe' if gufo else 'llama-server.exe'
    required = [home / exe, weights[cfg['quant']]]
    issues = []
    if cfg['depth']:
        required.append(drafts[cfg['draft']])
    if cfg['quant'] != 'bf16':
        required.append(base / 'models' / (cfg['quant'] + '.json'))
    if cfg['engine'] == 'gufo3' and cfg['precision'] != 'both':
        required += [weights['Q4_U'], base / 'models/Q4_U.json']
    if cfg['engine'] != 'stock':
        pins = home / 'verified.json'
        required.append(pins)
        if regular(pins):
            try:
                if pins.stat().st_size > 2**20:
                    raise ValueError()
                data = json.loads(pins.read_text(encoding='utf-8-sig'))
                if not isinstance(data, dict) or exe not in data:
                    raise ValueError()
                for name, digest in data.items():
                    if (not name or Path(name).name != name or ':' in name or '\\' in name or
                            not isinstance(digest, str) or not re.fullmatch('[0-9a-fA-F]{64}', digest)):
                        raise ValueError()
                    required.append(home / name)
            except (OSError, ValueError):
                issues.append('실행 파일 검증 목록 오류 · verified.json')
    if gufo:
        if cfg['engine'] != 'franz':
            required += [base / 'native' / 'gufo' / f for f in ('tokenizer.json', 'tokenizer_config.json')]
        try:
            rock(base)
        except (OSError, RuntimeError) as exc:
            issues.append(str(exc))
    if portable:
        required.extend(base / f for f in ('py/python.exe', 'glimmer.py', 'config/selected.json',
                                           'session.py', 'project_context.py', 'edit_preview.py', 'coding.py'))
    for f in dict.fromkeys(required):
        if not regular(f):
            issues.append('파일 누락 · ' + (f.relative_to(base).as_posix() if f.is_relative_to(base) else f.name))
    return issues
