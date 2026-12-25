# Only invoke manually once the separate optimization thread has finished.
param([ValidateSet('status','begin','restore')][string]$Action='status',[int]$ExpectedPid=0)
$ErrorActionPreference='Stop'
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$root=(Resolve-Path -LiteralPath (Join-Path $base '..')).Path
$homeApp=Join-Path $root 'Mistral-5-Nano-Fast'
$controller=Join-Path $homeApp 'center'
$exe=Join-Path $homeApp 'py\python.exe'
$file=Join-Path $base 'run\m5-restore.json'
$uri='http://127.0.0.1:18284'
function Get-VerifiedCenterStatus {
  $s=Invoke-RestMethod -Uri ($uri+'/lab/status') -TimeoutSec 5 -MaximumRedirection 0
  if(!$s.ready -or !$s.codeReady -or $s.center -ne 'mistral-nano-center-v1' -or $s.model -ne 'mistral-5-nano-local' -or $s.mode -ne 'fast' -or $s.centerProfile -ne 'turbolong' -or $s.context -ne 1048576 -or $s.effort -ne 'high' -or $s.configuredSlots -ne 1){throw 'Different center configuration'}
  $proc=Get-CimInstance Win32_Process -Filter "ProcessId=$($s.centerPid)"
  if($proc.ExecutablePath -ne $exe -or $proc.CommandLine -notmatch ' -I -B -S -u -X utf8 host_code\.py turbolong$'){throw 'Unexpected launcher'}
  $engine=@(Get-CimInstance Win32_Process -Filter "Name='gufo-turbo.exe'"|Where-Object {$_.ParentProcessId -eq $s.centerPid -and $_.ExecutablePath -eq (Join-Path $homeApp 'native\gufo-turbo.exe')})
  if($engine.Count -ne 1){throw 'Unexpected engine'}
  return $s
}
function Show-M5State($s) {
  $s|Select-Object centerPid,centerProfile,effort,context,active,ready,configuredSlots,configuredCache |ConvertTo-Json -Compress
}
if($Action -eq 'status'){Show-M5State (Get-VerifiedCenterStatus);return}
if($Action -eq 'begin'){
  if($ExpectedPid -le 0){throw 'Verify expected controller first'}
  if(Test-Path -LiteralPath $file){throw 'Outstanding maintenance record'}
  $s=Get-VerifiedCenterStatus
  if($s.centerPid -ne $ExpectedPid -or $s.active -ne 0){throw 'In use or changed'}
  $digests=@{}
  foreach($n in 'native\gufo-turbo.exe','center\host_code.py','runtime.py','web.py','py\python.exe'){
    $d=Get-Item -LiteralPath (Join-Path $homeApp $n)
    if($d.LinkType){throw 'Different service files'}
    $digests[$n]=(Get-FileHash -LiteralPath $d.FullName).Hash
  }
  Start-Sleep -Seconds 5
  $current=Get-VerifiedCenterStatus
  if($current.centerInstance -ne $s.centerInstance -or $current.centerPid -ne $ExpectedPid -or $current.active -ne 0){throw 'Service changed or active'}
  $snapshot=[PSCustomObject]@{started=[DateTimeOffset]::Now.ToString('o');pid=$s.centerPid;files=$digests;profile=$s.centerProfile;cache=$s.configuredCache}
  $snapshot|ConvertTo-Json -Depth 5 |Set-Content -LiteralPath $file -Encoding utf8NoBOM
  $r=Invoke-RestMethod -Uri ($uri+'/lab/center-stop') -Method Post -ContentType application/json -Headers @{'X-Nano-Local'='1';'X-Center-Instance'=$current.centerInstance} -Body '' -TimeoutSec 8 -MaximumRedirection 0
  if(!$r.ok){throw 'Shutdown refused'}
  for($attempt=0;$attempt -lt 120;$attempt++){
    if(!(Get-Process -Id $ExpectedPid -ErrorAction SilentlyContinue)){Write-Output 'M5 stopped cleanly';return}
    Start-Sleep -Milliseconds 500
  }
  throw 'Still stopping'
}
if($Action -eq 'restore'){
 if(!(Test-Path -LiteralPath $file)){throw 'No M5 server was stopped by this project'}
 $record=Get-Content -LiteralPath $file -Raw|ConvertFrom-Json -AsHashtable
 if($record.profile -ne 'turbolong'){throw 'Unknown initial profile'}
 foreach($n in 'native\gufo-turbo.exe','center\host_code.py','runtime.py','web.py','py\python.exe'){
   if((Get-FileHash -LiteralPath (Join-Path $homeApp $n)).Hash -ne $record.files[$n]){throw 'Another change occurred during the benchmark'}
 }
 if(!(Get-NetTCPConnection -LocalPort 18284 -State Listen -ErrorAction SilentlyContinue)){
  if(Get-Process -Name gufo,gufo-turbo,gufo-plus,llama-server -ErrorAction SilentlyContinue){throw 'Another model is still running'}
  $worker=Start-Process -FilePath $exe -WorkingDirectory $controller -WindowStyle Hidden -ArgumentList '-I','-B','-S','-u','-X','utf8','host_code.py','turbolong' -PassThru
  for($n=0;$n -lt 250;$n++){
    if($worker.HasExited){throw 'M5 controller failed to start'}
    Start-Sleep -Seconds 1
    try{$s=Invoke-RestMethod -Uri ($uri+'/lab/status') -TimeoutSec 4 -MaximumRedirection 0}catch{continue}
    if($s.ready -and $s.centerPid -eq $worker.Id){break}
    if($s.error){throw 'M5 reported startup error'}
  }
 }
 $ok=Get-VerifiedCenterStatus
 Show-M5State $ok
 $record.restored=[DateTimeOffset]::Now.ToString('o')
 $record.restoredCache=$ok.configuredCache
 $record.pidAfter=$ok.centerPid
 $record|ConvertTo-Json -Depth 6|Set-Content -LiteralPath (Join-Path $base 'reports\m5-restore.json') -Encoding utf8NoBOM
 Remove-Item -LiteralPath $file
}
