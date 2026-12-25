param([ValidateSet('source','native','final')][string]$Mode='source')
$ErrorActionPreference='Stop'
$base=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$tool=Join-Path $env:ProgramData 'Microsoft\Windows Defender\Platform\CurrentVersion\MpCmdRun.exe'
if(!(Test-Path -LiteralPath $tool)){$tool=Join-Path $env:ProgramFiles 'Windows Defender\MpCmdRun.exe'}
$sign=Get-AuthenticodeSignature -LiteralPath $tool
if($sign.Status -ne 'Valid' -or $sign.SignerCertificate.Subject -notmatch 'Microsoft'){throw 'Defender signature unavailable'}
$mp=Get-MpComputerStatus
if(!$mp.AntivirusEnabled){throw 'Defender unavailable'}
$names=if($Mode -eq 'source'){@('sources','models','tools','bench','tests')}elseif($Mode -eq 'native'){@('native')}else{@('models','native','tools','bench')}
$files=@(Get-ChildItem -LiteralPath $base -File | Where-Object {$_.Extension -in '.cmd','.py','.ps1'})
foreach($dir in $names){$files+=@(Get-ChildItem -LiteralPath (Join-Path $base $dir) -Recurse -File | Where-Object {$_.Extension -in '.exe','.dll','.py','.mjs','.cmd','.hpp','.cpp','.ps1','.zip','.gguf'})}
$checked=foreach($file in $files){
 if($file.LinkType -or !$file.FullName.StartsWith($base+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Invalid path'}
 $before=$file.LastWriteTimeUtc
 $msg=(& $tool -Scan -ScanType 3 -File $file.FullName -DisableRemediation 2>&1) -join ' '
 if($LASTEXITCODE -ne 0 -or $msg -notmatch 'found no threats|위협을 찾지 못|위협이 발견되지 않았|위협 없음'){throw "$($file.Name) $msg"}
 if((Get-Item -LiteralPath $file.FullName).LastWriteTimeUtc -ne $before){throw 'Concurrent change'}
 [PSCustomObject]@{file=$file.FullName.Substring($base.Length+1);bytes=$file.Length;ok=$true}
}
[PSCustomObject]@{at=[DateTimeOffset]::Now.ToString('o');version=$mp.AntivirusSignatureVersion;results=@($checked)}|ConvertTo-Json -Depth 4|Set-Content -LiteralPath (Join-Path $base "reports\scan-$Mode.json") -Encoding utf8NoBOM
Write-Output "$($checked.Count) files checked"
