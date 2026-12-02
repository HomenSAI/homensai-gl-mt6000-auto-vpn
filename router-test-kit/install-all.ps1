# HomenS.AI Auto VPN: install with ONE command from a Windows 10/11 computer.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\install-all.ps1 -Fingerprint FP -Router 192.168.8.1
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\install-all.ps1 -Router 192.168.8.1 -BackupOnly
#   (-ExecutionPolicy Bypass on the command line applies to this one process only; it changes no system setting.)
#
# FP is the release key fingerprint YOU took from a source other than the downloaded archive (guide section 0). Check the
# kit with the commands of guide section 0 before you run this script: a script cannot vouch for itself.
# It first runs pc-prerequisites.ps1, which installs the missing free tools with winget from the official source (Git for
# Windows: Git Bash with ssh, scp, sha256sum, openssl, gpg; 7-Zip), and then runs the same steps as install-all.sh inside
# Git Bash: signed kit list, HTTPS download, size, sha256 and usign signature checked on this computer, host key,
# encrypted backup (GnuPG; you type the password), install, verify.
# It never accepts the terms, never starts Auto, never changes Windows settings and writes no secrets.
# Every value is checked here (\z: no trailing line break) and again in install-all.sh; the values are passed as separate
# arguments, never as a command string. Options: the same as install-all.sh; -Check only checks the computer, kit, files.
# Tests: router/tests/test_install_all.py.
[CmdletBinding()]
param(
    [ValidatePattern('^[0-9a-fA-F]{64}\z')][string]$Fingerprint,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.-]{0,252}\z')][string]$Router,
    [ValidateRange(1, 65535)][int]$Port = 22,
    [string]$Identity,
    [ValidatePattern('^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) [A-Za-z0-9+/]{40,800}={0,2}\z')][string]$HostKey,
    [ValidatePattern('^v[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(-[A-Za-z0-9.]{1,32})?\z')][string]$Tag,
    [string]$FromDir,
    [switch]$BackupOnly,
    [switch]$InstallRouterPackages,
    [switch]$NoPcBackup,
    [switch]$Check,
    [switch]$SkipPrerequisites,
    # Where Git for Windows is looked for (tests point it at a fake folder).
    [string]$ProgramFilesRoot = $env:ProgramFiles
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Stop-Install([string]$code, [string]$text, [int]$rc = 1) {
    Write-Output "STOP: ${code}: $text"
    exit $rc
}
# a path given by the person -> an existing item -> forward slashes, which Git Bash reads as a Windows path
function ConvertTo-BashPath([string]$path, [string]$kind) {
    if ($path -match "[`r`n`"']" -or $path.StartsWith('-')) { Stop-Install 'INSTALL-USAGE' "bad $kind path" 2 }
    $type = 'Leaf'; if ($kind -eq 'folder') { $type = 'Container' }
    if (-not (Test-Path -LiteralPath $path -PathType $type)) { Stop-Install 'INSTALL-USAGE' "$kind not found: $path" 2 }
    return ((Resolve-Path -LiteralPath $path).ProviderPath -replace '\\', '/')
}

$kit = $PSScriptRoot
$pf = $ProgramFilesRoot
if (-not $pf) { $pf = 'C:\Program Files' }
$bash = Join-Path $pf 'Git\bin\bash.exe'

$shArgs = New-Object System.Collections.Generic.List[string]
if ($Router) { $shArgs.Add('--router'); $shArgs.Add($Router) }
$shArgs.Add('--port'); $shArgs.Add([string]$Port)
if ($Identity) { $shArgs.Add('--identity'); $shArgs.Add((ConvertTo-BashPath $Identity 'file')) }
if ($HostKey) { $shArgs.Add('--hostkey'); $shArgs.Add($HostKey) }
if ($BackupOnly) {
    if (-not $Router) { Stop-Install 'INSTALL-USAGE' '-Router ROUTER_ADDRESS is required' 2 }
    $shArgs.Add('--backup-only')
} else {
    if (-not $Router -and -not $Check) { Stop-Install 'INSTALL-USAGE' '-Router ROUTER_ADDRESS is required (guide section 3 shows how to find it)' 2 }
    if (-not $Fingerprint) { Stop-Install 'FINGERPRINT-NEEDED' '-Fingerprint: the release key fingerprint you took from a source other than this archive (guide section 0)' 2 }
    $shArgs.Add('--fingerprint'); $shArgs.Add($Fingerprint.ToLowerInvariant())
    # REVIEW-2 N-11: the release is chosen by the person, never taken from the archive alone
    if (-not $Tag) { Stop-Install 'INSTALL-USAGE' '-Tag is required: the release you chose on the release page, for example v2.1.0-alpha12' 2 }
    $shArgs.Add('--tag'); $shArgs.Add($Tag)
    if ($FromDir) { $shArgs.Add('--from-dir'); $shArgs.Add((ConvertTo-BashPath $FromDir 'folder')) }
    if ($InstallRouterPackages) { $shArgs.Add('--install-router-packages') }
    if ($NoPcBackup) { $shArgs.Add('--no-pc-backup') }
    if ($Check) { $shArgs.Add('--check') }

    Write-Output '== HomenS.AI Auto VPN: one-command install for Windows =='
    if (-not $SkipPrerequisites) {
        $pre = Join-Path $kit 'pc-prerequisites.ps1'
        if ($Check) { & $pre -Check -ProgramFilesRoot $pf } else { & $pre -ProgramFilesRoot $pf }
        if ($LASTEXITCODE -ne 0) {
            Stop-Install 'PC-PREREQUISITES-NOT-READY' 'the FIX lines above say what is missing; after an installation open a NEW PowerShell window and run this command again'
        }
    }
}
if (-not (Test-Path -LiteralPath $bash -PathType Leaf)) {
    Stop-Install 'PC-PREREQUISITES-NOT-READY' "Git Bash not found ($bash): run pc-prerequisites.ps1 (installs Git for Windows with winget), then open a new PowerShell window"
}
$script = Join-Path $kit 'install-all.sh'
if (-not (Test-Path -LiteralPath $script -PathType Leaf)) { Stop-Install 'KIT-INCOMPLETE' 'install-all.sh is missing next to install-all.ps1: unpack the whole release archive again' }
$scriptPath = (Resolve-Path -LiteralPath $script).ProviderPath -replace '\\', '/'
Write-Output "running the install steps in Git Bash ($bash)"
& $bash --noprofile --norc $scriptPath @shArgs
exit $LASTEXITCODE
