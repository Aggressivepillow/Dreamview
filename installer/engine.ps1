# Puts the PC engine (ClosedRGB, GPL) into the folder the installer packs, with its source code beside it. Everything is pinned, so a release
# carries exactly what was reviewed here. Nothing of it is kept in this repository.
param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'
$engine=@{Version='1.1.0';Sha256='6ac56ea42f94eaf7749bb305a9f3f74c4321a0d5a869566baa37805b908879a0';Commit='abfe9e75b375e5184f464ff2ab01d169f7060a5c'}
$modules=@{Tag='0.2.11';Commit='52a7e53'}          # the PawnIO modules (LGPL) that come with it

function Source($repo,$ref,$commit,$zip) {
  $at=Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
  git -c advice.detachedHead=false clone --quiet --depth 1 --branch $ref "https://github.com/$repo.git" $at
  if ($LASTEXITCODE -ne 0) { throw "could not get the source of $repo" }
  $head=git -C $at rev-parse HEAD
  if (-not $head.StartsWith($commit)) { throw "$repo $ref is $head, not $commit" }
  git -C $at archive --format=zip -o $zip HEAD
  if ($LASTEXITCODE -ne 0) { throw "could not pack the source of $repo" }
}

New-Item -ItemType Directory -Force "$Out\source" | Out-Null
$Out=(Resolve-Path $Out).Path
$zip=Join-Path ([IO.Path]::GetTempPath()) 'ClosedRGB.zip'
Invoke-WebRequest "https://github.com/Aggressivepillow/ClosedRGB/releases/download/v$($engine.Version)/ClosedRGB-v$($engine.Version)-windows-x64.zip" -OutFile $zip -UseBasicParsing
if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $engine.Sha256) { throw 'The PC engine download is not the pinned file.' }
Expand-Archive $zip $Out -Force
# PawnIO's own installer is left out: the engine's install.bat fetches it, by SHA-256, only on a PC that does not have PawnIO.
Remove-Item "$Out\tools\PawnIO_setup.exe"
Source 'Aggressivepillow/ClosedRGB' "v$($engine.Version)" $engine.Commit "$Out\source\ClosedRGB-source.zip"
Source 'namazso/PawnIO.Modules' $modules.Tag $modules.Commit "$Out\source\PawnIO.Modules-source.zip"
@"
This folder is the PC engine, ClosedRGB $($engine.Version), a separate program under the GNU GPL version 2 or later (LICENSE, NOTICE).
Dreamview (MIT) talks to it through files and shared memory.
Its source code is source\ClosedRGB-source.zip, and https://github.com/Aggressivepillow/ClosedRGB
The PawnIO modules (*.bin) are under LGPL-2.1-or-later: source\PawnIO.Modules-source.zip, and DEPENDENCIES.md.
PawnIO's own installer, which NOTICE mentions, is not included here. install.bat downloads it if PawnIO is missing.
"@ | Set-Content "$Out\SOURCE.txt" -Encoding utf8
