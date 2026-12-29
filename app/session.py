"""Opt-in local Glimmer session. Only a verified idle M5 instance can be paused.
The normal dedicated Glimmer launchers never stop or replace other services."""
import sys,os,ctypes,subprocess,time,json,hashlib,http.client,socket,secrets
from pathlib import Path
from ctypes import wintypes as w
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
import glimmer
OTHER=HOME.parent/'Mistral-5-Nano-Fast'
PY=OTHER/'py/python.exe'
MARK=HOME/'run/user-session.json'
def live():
 with socket.socket()as s:
  s.settimeout(2)
  return s.connect_ex(('127.0.0.1',18284))==0
def status(stop=None):
 c=http.client.HTTPConnection('127.0.0.1',18284,timeout=8)
 try:
  if stop is None:c.request('GET','/lab/status')
  else:c.request('POST','/lab/center-stop',body=b'',headers={'X-Nano-Local':'1','X-Center-Instance':stop,'Content-Type':'application/json'})
  r=c.getresponse()
  if r.status!=200:raise RuntimeError('M5가 사용 중이거나 대상이 바뀌었습니다.')
  return json.loads(r.read(65536))
 finally:c.close()
def image(pid):
 if type(pid)!=int or not 0<pid<2**32:raise ValueError('invalid controller pid')
 kernel=ctypes.WinDLL('kernel32',use_last_error=True)
 start=kernel.OpenProcess;start.argtypes=[w.DWORD,w.BOOL,w.DWORD];start.restype=w.HANDLE
 read=kernel.QueryFullProcessImageNameW;read.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,ctypes.POINTER(w.DWORD)];read.restype=w.BOOL
 close=kernel.CloseHandle;close.argtypes=[w.HANDLE];close.restype=w.BOOL
 process=start(0x1000,False,pid)
 if not process:raise RuntimeError('M5 실행 경로를 확인하지 못했습니다.')
 try:
  size=w.DWORD(32768);name=ctypes.create_unicode_buffer(size.value)
  if not read(process,0,name,ctypes.byref(size)):raise RuntimeError('M5 식별 실패')
  return Path(name.value)
 finally:close(process)
def identity(s,owner=None):
 expected=dict(center='mistral-nano-center-v1',centerProfile='turbolong',model='mistral-5-nano-local',mode='fast',active=0,context=1048576,configuredSlots=1,ready=True,codeReady=True,effort='high')
 if any(s.get(k)!=v for k,v in expected.items()) or not s.get('centerInstance') or s.get('error'):
  raise RuntimeError('터보 긴 문서 HIGH 설정의 유휴 M5에만 연결할 수 있습니다.')
 pid=s['centerPid']
 if owner and owner!=pid or not image(pid).samefile(PY):raise RuntimeError('M5 실행기가 달라졌습니다.')
 return pid
def pins():
 return {n:glimmer.sha(OTHER/n)for n in ['py/python.exe','center/host_code.py','native/gufo-turbo.exe','runtime.py','web.py']}
def restore():
 data=glimmer.read(MARK)
 if data.get('files')!=pins():raise RuntimeError('M5 파일이 바뀌어 복구를 보류합니다.')
 if not live():
  glimmer.exclusive()
  child=subprocess.Popen([PY,'-I','-B','-S','-u','-X','utf8','host_code.py','turbolong'],cwd=OTHER/'center',stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
  for _ in range(240):
   if child.poll()!=None:raise RuntimeError('M5 재시작 실패')
   time.sleep(1)
   try:s=status()
   except (OSError,ValueError,http.client.HTTPException):continue
   if s.get('ready'):identity(s,child.pid);break
  else:raise TimeoutError('M5 준비 시간이 초과되었습니다.')
 else:identity(status())
 MARK.unlink();print('M5 기존 프로필이 다시 준비되었습니다.')
def start():
 if '--check' in sys.argv[1:] or '--help' in sys.argv[1:] or '-h' in sys.argv[1:]:
  return glimmer.main()
 benchmark=HOME/'run/m5-restore.json'
 if benchmark.exists():raise RuntimeError('성능 비교 중입니다. 끝나면 다시 실행하세요.')
 if MARK.exists():
  previous=MARK.stat()
  choice=input('중단된 전환 · Y: M5 복구 / N: 기록을 별도 보관하고 Glimmer 시작 / Enter: 취소 > ').strip().lower()
  if choice=='y':return restore()
  if choice!='n':return
  # Declining recovery never launches or stops M5. Leave a live session alone.
  if live():raise RuntimeError('M5가 실행 중이어서 전환 기록을 유지합니다.')
  glimmer.exclusive()
  current=MARK.stat()
  if (not os.path.samestat(previous,current) or previous.st_mtime_ns!=current.st_mtime_ns
      or previous.st_size!=current.st_size or MARK.is_symlink()):
   raise RuntimeError('전환 기록이 변경되었습니다. 다시 확인하세요.')
  archive=MARK.with_name('user-session-'+secrets.token_hex(8)+'.bak')
  MARK.rename(archive)
  print('기존 전환 기록 보관 위치',archive)
  if live() or MARK.exists() or benchmark.exists():raise RuntimeError('다른 세션이 시작되었습니다.')
  return glimmer.main()
 if not live():return glimmer.main()
 # A missing runtime or optional model must never cost another session its cache.
 args,profile=glimmer.options()
 glimmer.command(profile,args.port)
 state=status();owner=identity(state)
 if input('유휴 M5를 잠시 종료할까요? RAM 캐시와 임시 첨부는 사라집니다. /exit로 종료하면 M5를 복구합니다. [Y/N] ').strip().lower()!='y':return
 info=pins();current=status()
 if identity(current,owner)!=owner or state['centerInstance']!=current['centerInstance']:raise RuntimeError('세션이 바뀌었습니다.')
 with MARK.open('x',encoding='utf8')as f:json.dump(dict(files=info,pid=owner),f)
 reply=status(current['centerInstance'])
 if not reply.get('ok'):raise RuntimeError('종료 거절')
 try:
  for _ in range(80):
   time.sleep(.5)
   try:glimmer.exclusive();break
   except RuntimeError:continue
  else:raise RuntimeError('다른 모델이 작동하고 있습니다.')
  glimmer.main()
 finally:restore()
if __name__=='__main__':
 try:start()
 except (KeyboardInterrupt,EOFError):pass
 except (RuntimeError,ValueError,OSError)as exc:print('실행 상태 확인 필요',exc);sys.exit(1)

