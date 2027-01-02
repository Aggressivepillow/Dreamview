# Builds the PC engine (ClosedRGB, GPL) from a pinned commit into the folder the installer packs, with that source beside it, so a release carries
# exactly what was reviewed. Nothing of it is kept in this repository. Needs CMake and Visual C++, as GitHub's Windows runners have.
param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $here=Get-Location
$engine=@{Version='1.2.0';Commit='11e4b9492d6314766adb24d6b630203a2ff06d47'}          # built from this source, here
$modules=@{Tag='0.2.11';Commit='52a7e53'}          # the PawnIO modules (LGPL) that come with it

function Source($repo,$ref,$commit,$zip) {
  $at=Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
  git init --quiet $at
  git -C $at fetch --quiet --depth 1 "https://github.com/$repo.git" $ref
  if ($LASTEXITCODE -ne 0) { throw "could not get the source of $repo" }
  git -C $at -c advice.detachedHead=false checkout --quiet FETCH_HEAD
  $head=git -C $at rev-parse HEAD
  if (-not $head.StartsWith($commit)) { throw "$repo is $head, not $commit" }
  if ($zip) { git -C $at archive --format=zip -o $zip HEAD; if ($LASTEXITCODE -ne 0) { throw "could not pack the source of $repo" } }
  $at
}

New-Item -ItemType Directory -Force "$Out\source" | Out-Null
$Out=(Resolve-Path $Out).Path
$code=Source 'Aggressivepillow/ClosedRGB' $engine.Commit $engine.Commit "$Out\source\ClosedRGB-source.zip"
cmake -S $code -B "$code\build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTS=OFF -DBUILD_TOOLS=OFF
if ($LASTEXITCODE -ne 0) { throw 'The PC engine did not configure.' }
cmake --build "$code\build" --config Release --parallel
if ($LASTEXITCODE -ne 0) { throw 'The PC engine did not build.' }
& "$code\release\package.ps1" -Out $Out -Bin "$code\build\Release"
Set-Location $here
# Dreamview is the only window: the engine's own stays out, and "headless" has its installer take an earlier one away.
# PawnIO's own installer is left out too: install.bat fetches it, by SHA-256, only on a PC that does not have PawnIO.
Remove-Item "$Out\ClosedRGB_GUI.exe","$Out\tools\PawnIO_setup.exe"
Set-Content "$Out\headless" 'Installed without the ClosedRGB window: Dreamview has the controls.'
$null=Source 'namazso/PawnIO.Modules' $modules.Tag $modules.Commit "$Out\source\PawnIO.Modules-source.zip"
@"
This folder is the PC engine, ClosedRGB $($engine.Version), a separate program under the GNU GPL version 2 or later (LICENSE, NOTICE).
Dreamview (MIT) talks to it through files and shared memory.
Its source code is source\ClosedRGB-source.zip, and https://github.com/Aggressivepillow/ClosedRGB
The PawnIO modules (*.bin) are under LGPL-2.1-or-later: source\PawnIO.Modules-source.zip, and DEPENDENCIES.md.
PawnIO's own installer, which NOTICE mentions, is not included here. install.bat downloads it if PawnIO is missing.
"@ | Set-Content "$Out\SOURCE.txt" -Encoding utf8
