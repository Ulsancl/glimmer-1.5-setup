"""One explicitly selected file, one pending review and one in-memory undo."""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from pathlib import Path
import codecs
import difflib
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unicodedata
import warnings

from project_context import Files, LIMIT, SECRET


CHANGED = '파일이나 경로가 변경되었습니다. 다시 선택하세요.'
BAD_JSON = 'changes 배열과 before, after 문자열만 담은 JSON 객체가 필요합니다.'
MAX_CHANGES = 12


def _unsafe(c):
    return c not in '\t\n' and unicodedata.category(c) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'}


def _lf(s):
    s = s.replace('\r\n', '\n')
    if '\r' in s or '\0' in s:
        raise ValueError('허용하지 않는 줄바꿈 또는 바이너리 문자입니다.')
    return s


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(BAD_JSON)
    return result


def _reject_constant(_):
    raise ValueError(BAD_JSON)


def _parse(text):
    try:
        return json.loads(text, object_pairs_hook=_unique, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ValueError(BAD_JSON) from None


def _edit(source, proposal):
    if isinstance(proposal, str):
        if len(proposal) > 8*LIMIT:
            raise ValueError('제안이 너무 큽니다.')
        proposal = _parse(proposal)
    if type(proposal) is not dict or proposal.keys() != {'changes'}:
        raise ValueError(BAD_JSON)
    changes = proposal['changes']
    if type(changes) is not list or len(changes) > MAX_CHANGES:
        raise ValueError(f'변경은 한 번에 0~{MAX_CHANGES}개까지 가능합니다.')
    if not changes:
        return source
    spans = []
    for item in changes:
        if (type(item) is not dict or item.keys() != {'before', 'after'} or
                not all(type(x) is str and len(x) <= LIMIT for x in item.values())):
            raise ValueError(BAD_JSON)
        before, after = _lf(item['before']), _lf(item['after'])
        if not before.strip() or before == after or any(map(_unsafe, after)):
            raise ValueError('빈 기준, 동일한 교체 또는 숨은 제어 문자는 허용하지 않습니다.')
        start = source.find(before)
        # str.count alone would miss overlapping matches such as "aa" in "aaa".
        if start < 0 or source.find(before, start+1) >= 0:
            raise ValueError('before가 원문에 정확히 한 번 나타나야 합니다.')
        spans.append((start, start+len(before), after))
    result = []
    pos = 0
    for start, end, after in sorted(spans):
        if start < pos:
            raise ValueError('교체 구간이 겹칩니다.')
        result.extend((source[pos:start], after))
        pos = end
    result.append(source[pos:])
    text = ''.join(result)
    if not text.strip() or text == source or SECRET.search(text):
        raise ValueError('빈 파일, 변경 없는 결과 또는 민감한 내용은 저장하지 않습니다.')
    return text


def _check_js(suffix, text):
    # Do not search the project or load NODE_OPTIONS, package scripts or plug-ins.
    executable = shutil.which('node')
    if not executable:
        raise ValueError('Node 구문 검사기를 찾지 못했습니다.')
    node = Path(executable).resolve(strict=True)
    trusted = ([Path(os.environ.get('ProgramFiles', r'C:\Program Files'))]
               if os.name == 'nt' else [Path('/usr/bin'), Path('/usr/local/bin')])
    if node.name.lower() != ('node.exe' if os.name == 'nt' else 'node') or not any(
            node.is_relative_to(root) for root in trusted):
        raise ValueError('신뢰할 수 있는 Node 설치가 필요합니다.')
    modes = {'.mjs': ('module',), '.cjs': ('commonjs',)}.get(suffix, ('module','commonjs'))
    for mode in modes:
        try:
            result = subprocess.run(
                [str(node), '--check', '--input-type='+mode, '-'], input=text.encode(),
                cwd=node.parent, env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR')},
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise ValueError('JavaScript 구문 검사 시간이 초과되었습니다.') from None
        if result.returncode == 0:
            return
    raise ValueError('변경 후 JavaScript 구문을 확인하세요.')


def _syntax(path, text):
    suffix = path.suffix.lower()
    if suffix == '.py':
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                compile(text, '<preview>', 'exec', dont_inherit=True)
        except (SyntaxError, ValueError, RecursionError, OverflowError) as e:
            line = getattr(e, 'lineno', None)
            raise ValueError('변경 후 Python 구문 오류' + (f' ({line}행)' if line else '')) from None
    elif suffix == '.json':
        try:
            _parse(text)
        except ValueError:
            raise ValueError('변경 후 JSON 문법 또는 중복 키를 확인하세요.') from None
    elif suffix in {'.js', '.cjs', '.mjs'}:
        _check_js(suffix, text)


def _diff(name, old, new):
    def lines(text):
        # Split only on LF, as splitlines would turn control codes into fake rows.
        parts = text.split('\n')
        return [s+'\n' for s in parts[:-1]] + ([parts[-1]] if parts[-1] else [])

    output = []
    for row in difflib.unified_diff(lines(old), lines(new), 'a/'+name, 'b/'+name):
        safe = ''.join(('\\u%04x' % ord(c)) if _unsafe(c) else c for c in row)
        output.append(safe if safe.endswith('\n') else safe+'\n\\ No newline at end of file\n')
    return ''.join(output)


def _identity(s):
    return (s.st_dev, s.st_ino)


def _stamp(s):
    return (_identity(s), s.st_size, s.st_mtime_ns, s.st_nlink, s.st_mode)


def _plain(path, directory):
    s = path.lstat()
    valid = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    if not valid or getattr(s, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(CHANGED)
    return s


@contextmanager
def _pin(path, directory):
    """Deny directory renames and file writes on Windows while validating a commit."""
    if os.name != 'nt':
        yield
        return
    import ctypes as c
    from ctypes import wintypes as w
    kernel = c.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (w.LPCWSTR,w.DWORD,w.DWORD,w.LPVOID,w.DWORD,w.DWORD,w.HANDLE)
    create.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    # OPEN_EXISTING, OPEN_REPARSE_POINT, BACKUP_SEMANTICS. Share deletion on
    # the file only because ReplaceFileW must rename the old file atomically.
    share = 0x1 | (0x2 if directory else 0x4)
    handle = create(str(path), 0x80000000, share, None, 3, 0x02200000, None)
    if handle == w.HANDLE(-1).value:
        raise OSError('파일을 잠글 수 없습니다.')
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


def _replace(temp, target):
    if os.name != 'nt':
        os.replace(temp, target)
        return
    # Preserve target ACLs and alternate streams. Never fall back to deleting
    # the target or truncating it in place if the OS refuses replacement.
    import ctypes as c
    from ctypes import wintypes as w
    replace = c.WinDLL('kernel32', use_last_error=True).ReplaceFileW
    replace.argtypes = (w.LPCWSTR,w.LPCWSTR,w.LPCWSTR,w.DWORD,w.LPVOID,w.LPVOID)
    replace.restype = w.BOOL
    if not replace(str(target), str(temp), None, 0, None, None):
        raise OSError('원자적 교체를 완료하지 못했습니다.')


@dataclass(frozen=True)
class _Snapshot:
    path: Path
    parents: tuple
    stamp: tuple
    digest: bytes
    data: bytes

    def text(self):
        try:
            raw = self.data.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise ValueError('UTF-8 소스 파일만 지원합니다.') from None
        if '\r\n' in raw and '\n' in raw.replace('\r\n',''):
            raise ValueError('혼합 줄바꿈은 안전하게 편집할 수 없습니다.')
        return _lf(raw)

    def encode(self, text):
        if b'\r\n' in self.data:
            text = text.replace('\n', '\r\n')
        bom = codecs.BOM_UTF8 if self.data.startswith(codecs.BOM_UTF8) else b''
        body = text.encode()
        if len(body) > LIMIT:
            raise ValueError('편집 범위는 전체 파일 64KB 이하입니다.')
        return bom + body


def _snapshot(files, path):
    name = path.relative_to(files.root).as_posix()
    parent = files.root
    ids = [_identity(_plain(parent, True))]
    for part in path.relative_to(files.root).parts[:-1]:
        parent /= part
        ids.append(_identity(_plain(parent, True)))
    if files.path(name) != path:
        raise ValueError(CHANGED)
    initial = _plain(path, False)
    if not initial.st_mode & stat.S_IWUSR or initial.st_size > LIMIT+len(codecs.BOM_UTF8):
        raise ValueError('쓰기가 가능한 전체 64KB 이하 소스만 선택하세요.')
    with path.open('rb') as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(initial):
            raise ValueError(CHANGED)
        data = stream.read(LIMIT+4)
        if _stamp(os.fstat(stream.fileno())) != _stamp(initial):
            raise ValueError(CHANGED)
    final = _plain(path, False)
    if (len(data) != initial.st_size or _stamp(final) != _stamp(initial)
            or final.st_ctime_ns != initial.st_ctime_ns or files.path(name) != path):
        raise ValueError(CHANGED)
    return _Snapshot(path, tuple(ids), (_stamp(initial), initial.st_ctime_ns), hashlib.sha256(data).digest(), data)


def _write(files, expected, data):
    path = expected.path
    with ExitStack() as locks:
        parents = [files.root]
        for part in path.relative_to(files.root).parts[:-1]:
            parents.append(parents[-1]/part)
        for parent, identity in zip(parents, expected.parents, strict=True):
            locks.enter_context(_pin(parent, True))
            if _identity(_plain(parent, True)) != identity:
                raise ValueError(CHANGED)
        locks.enter_context(_pin(path, False))
        if _snapshot(files, path) != expected:
            raise ValueError(CHANGED)
        fd, raw = tempfile.mkstemp(dir=path.parent, prefix='.glimmer-', suffix='.tmp')
        temp = Path(raw)
        identity = _identity(os.fstat(fd))
        try:
            with os.fdopen(fd, 'wb') as output:
                if os.name != 'nt':
                    os.fchmod(output.fileno(), stat.S_IMODE(path.stat().st_mode))
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            if _identity(_plain(temp, False)) != identity or temp.read_bytes() != data:
                raise ValueError(CHANGED)
            if _snapshot(files, path) != expected:
                raise ValueError(CHANGED)
            _replace(temp, path)
        finally:
            try:
                if _identity(temp.lstat()) == identity:
                    temp.unlink()
            except FileNotFoundError:
                pass
        try:
            current = _snapshot(files, path)
            if current.data != data or current.parents != expected.parents:
                raise ValueError(CHANGED)
            return current
        except (OSError, ValueError):
            raise ValueError('교체 후 검증에 실패했습니다. 파일을 직접 확인하세요.') from None


class Editor:
    def __init__(self, files: Files):
        self.files = files
        try:
            self.root_id = _identity(_plain(files.root, True))
        except OSError:
            raise ValueError('작업 폴더를 확인할 수 없습니다.') from None
        self._undo = None
        self.cancel()

    def cancel(self):
        self._base = None
        self._proposal = None
        self._references = ()
        self._reference_stamp = ()

    def _reference_batch(self):
        batch = self.files.batch(self._references, [])
        if sum(len(body.encode()) for body, _, _ in batch) > 2 * LIMIT:
            raise ValueError('참고 파일 합계는 128KB까지입니다. /clear 후 행 또는 함수를 지정하세요.')
        return batch

    def references(self, names):
        if self._base is None or self._proposal is not None or len(names) > 8:
            raise ValueError('편집 대상을 먼저 고르고 읽기 전용 참고 범위를 8개 이하로 지정하세요.')
        self._references = tuple(names)
        batch = self._reference_batch()
        self._reference_stamp = tuple((key, digest) for _, key, digest in batch)
        return [body for body, key, _ in batch if self.files.root / key[0] != self._base.path]

    def _check_references(self):
        if self._references and self._reference_stamp != tuple(
                (key, digest) for _, key, digest in self._reference_batch()):
            raise ValueError('참고하던 코드가 바뀌었습니다. 다시 검토하세요.')

    def begin(self, name):
        self.cancel()
        if not isinstance(name, str) or any(_unsafe(c) or c in '\t\n' for c in name):
            raise ValueError('명시적인 상대 파일 경로를 입력하세요.')
        try:
            if _identity(_plain(self.files.root, True)) != self.root_id:
                raise ValueError(CHANGED)
            path = self.files.path(name)
            # Reuse the same full-selection policy as /read. No ranges or symbols.
            if any(_unsafe(c) or c in '\t\n' for c in path.relative_to(self.files.root).as_posix()):
                raise ValueError('안전하게 표시할 수 없는 경로입니다.')
            selected = self.files.batch([name], [])[0]
            base = _snapshot(self.files, path)
            text = base.text()
            if (not text or base.parents[0] != self.root_id or
                    hashlib.sha256(base.data.removeprefix(codecs.BOM_UTF8)).hexdigest() != selected[2]):
                raise ValueError(CHANGED)
        except OSError:
            raise ValueError('선택한 소스 파일을 확인할 수 없습니다.') from None
        except UnicodeError:
            raise ValueError('UTF-8 소스 파일만 지원합니다.') from None
        self._base = base
        return text

    def preview(self, model_text):
        self._proposal = None
        if self._base is None:
            raise ValueError('먼저 편집할 파일을 선택하세요.')
        try:
            if _snapshot(self.files, self._base.path) != self._base:
                raise ValueError(CHANGED)
            old = self._base.text()
            new = _edit(old, model_text)
            if new == old:
                self.cancel()
                return ''
            self._check_references()
            data = self._base.encode(new)
            _syntax(self._base.path, new)
            name = self._base.path.relative_to(self.files.root).as_posix()
            rendered = _diff(name, old, new)
        except OSError:
            raise ValueError('파일이나 구문 검사기를 확인할 수 없습니다.') from None
        self._proposal = data
        return rendered

    def apply(self):
        if self._proposal is None:
            raise ValueError('승인할 미리보기가 없습니다.')
        base, data = self._base, self._proposal
        self._check_references()
        self.cancel()
        try:
            current = _write(self.files, base, data)
        except OSError:
            raise ValueError('저장하지 못했습니다. 파일 상태와 권한을 확인하세요.') from None
        self._undo = (current, base.data)
        return current.path.relative_to(self.files.root).as_posix()

    def undo(self):
        self.cancel()
        if self._undo is None:
            raise ValueError('이 세션에서 되돌릴 편집이 없습니다.')
        latest, data = self._undo
        try:
            current = _write(self.files, latest, data)
        except OSError:
            raise ValueError('원복하지 못했습니다. 파일 상태와 권한을 확인하세요.') from None
        self._undo = None
        return current.path.relative_to(self.files.root).as_posix()
