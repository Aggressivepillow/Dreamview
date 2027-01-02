# Installs, updates over itself, and removes Dreamview on a throwaway Windows (CI). Do not run it on a PC with Dreamview on it.
param([Parameter(Mandatory)][string]$Setup,[Parameter(Mandatory)][string]$Version)
$ErrorActionPreference='Stop'
if (-not $env:CI) { throw 'For CI only.' }
function Run($file,$arguments,$seconds=120) {
  $p=if ($arguments) { Start-Process $file $arguments -PassThru } else { Start-Process $file -PassThru }
  if (-not $p.WaitForExit($seconds*1000)) { $p.Kill(); throw "$file did not finish." }
  $p.ExitCode
}
function Need($ok,$what) { if (-not $ok) { throw "Failed: $what" }; "ok: $what" }
$app="$env:LOCALAPPDATA\Programs\Dreamview"; $exe="$app\Dreamview.exe"; $data="$env:LOCALAPPDATA\Dreamview"
$quiet='/SILENT','/SUPPRESSMSGBOXES','/NORESTART'
New-Item -ItemType Directory -Force $data | Out-Null; Set-Content "$data\settings.json" '{"brightness":41}'

Need ((Run $Setup $quiet) -eq 0) 'installs without an administrator'
Need (Test-Path $exe) 'program is in place'
Need (-not (Test-Path "$app\pc-engine\ClosedRGB_GUI.exe")) 'no second window comes with it'
foreach ($file in 'headless','install.bat','ClosedRGB_Background.exe','LICENSE','SOURCE.txt','source\ClosedRGB-source.zip','source\PawnIO.Modules-source.zip') {
  Need (Test-Path "$app\pc-engine\$file") "PC engine has $file"
}
$shell=New-Object -ComObject WScript.Shell
foreach ($folder in 'Desktop','Programs') {
  $link=Join-Path ([Environment]::GetFolderPath($folder)) 'Dreamview.lnk'
  Need ((Test-Path $link) -and $shell.CreateShortcut($link).TargetPath -eq $exe) "$folder shortcut"
}
Need ((Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' | Where-Object DisplayName -eq "Dreamview $Version")) 'listed under Installed apps'
$env:DREAMVIEW_SMOKE='1'
Need ((Run $exe $null 60) -eq 0) 'installed program opens and closes'

# An update while Dreamview is still open: the installer has to wait for it, replace it, and open the new one.
Set-Content "$app\_internal\left-over.txt" 'old'
$env:DREAMVIEW_SMOKE_MS='15000'; $old=Start-Process $exe '--minimized' -PassThru; Start-Sleep 5
Need ((Run $exe $null 20) -eq 0) 'a second start shows the open one'
 $env:DREAMVIEW_SMOKE_MS='15000'
$setupRun=Start-Process $Setup ($quiet+'/UPDATE=1') -PassThru; Start-Sleep 1
Need (-not $old.HasExited -and -not $setupRun.HasExited) 'installer waits for the open program'
if (-not $setupRun.WaitForExit(120000)) { throw 'The update did not finish.' }
Need ($setupRun.ExitCode -eq 0) 'updates'
Need (-not (Test-Path "$app\_internal\left-over.txt")) 'old program files are gone'
Start-Sleep 2; $new=Get-Process Dreamview -ErrorAction SilentlyContinue | Where-Object Id -ne $old.Id
Need $new 'new program was opened'
$new | Wait-Process -Timeout 60
Need ((Get-Content "$data\settings.json" -Raw) -match '41') 'settings are kept'

$run='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if (-not (Test-Path $run)) { New-Item $run | Out-Null }; Set-ItemProperty $run Dreamview 'x'; Set-ItemProperty $run Other 'y'
Need ((Run "$app\unins000.exe" @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART')) -eq 0) 'removes'
Start-Sleep 3
Need (-not (Test-Path $exe)) 'program is gone'
Need (-not (Get-ItemProperty $run).Dreamview -and (Get-ItemProperty $run).Other -eq 'y') 'no longer starts with Windows, other programs still do'
Need (Test-Path "$data\settings.json") 'settings stay after removal'
Need (Test-Path "$app\pc-engine\uninstall.bat") 'the PC engine can still be removed'
