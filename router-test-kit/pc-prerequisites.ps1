# HomenS.AI Auto VPN install kit, computer side (Windows 10/11): check the tools the install guide runs on YOUR computer
# and install the missing ones, or update the ones older than the minimum, automatically with winget (the Windows Package
# Manager) from its official source: 7-Zip (id 7zip.7zip, https://www.7-zip.org, GNU LGPL) and Git for Windows (id Git.Git,
# https://git-scm.com, GNU GPL v2; it brings Git Bash with ssh, scp, ssh-keyscan, sha256sum and gpg).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\pc-prerequisites.ps1          (check + install)
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\router-test-kit\pc-prerequisites.ps1 -Check   (read-only)
#   (-ExecutionPolicy Bypass on the command line applies to this one process only; it changes no system setting.)
#
# Before changing anything it prints every package it will install or update, why and from where. The winget flags
# --accept-package-agreements --accept-source-agreements accept the free licenses named above and the terms of the winget
# source: run the script only if you agree. Without winget it prints the official download pages instead. It never touches
# the router and writes no secrets. Ends with "== RESULT: READY ==" (exit 0) or FIX lines and "== RESULT: NOT READY ==" (exit 1).
# Tests: router/tests/test_pc_prerequisites.py (fake winget and Program Files, when pwsh is available).
[CmdletBinding()]
param(
    [switch]$Check,
    # Where Git for Windows and 7-Zip are looked for. Default: the system Program Files. Tests point it at a fake folder
    # (Windows itself resets the ProgramFiles variable of a 64-bit process, so the variable cannot be faked).
    [string]$ProgramFilesRoot = $env:ProgramFiles
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$pf = $ProgramFilesRoot
if (-not $pf) { $pf = 'C:\Program Files' }
if (-not (Test-Path -LiteralPath $pf -PathType Container)) { throw "Program Files folder not found: $pf" }
$gitUsr = Join-Path $pf 'Git\usr\bin'
$gitBash = Join-Path $pf 'Git\bin\bash.exe'
$sevenZip = Join-Path $pf '7-Zip\7z.exe'
$winOpenSsh = Join-Path $env:SystemRoot 'System32\OpenSSH'

function Say([string]$text) { Write-Output $text }

# Finds a program: on PATH, in the Windows OpenSSH folder, or in Git for Windows (full path). Returns the path or $null.
function Find-Tool([string]$name) {
    $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    foreach ($dir in @($winOpenSsh, $gitUsr)) {
        if ($dir) {
            $p = Join-Path $dir ($name + '.exe')
            if (Test-Path -LiteralPath $p -PathType Leaf) { return $p }
        }
    }
    return $null
}

function Get-VersionText([string]$tool, [string]$path) {
    $ErrorActionPreference = 'Continue'   # ssh -V writes to stderr; Windows PowerShell 5.1 would turn that into an error
    try {
        switch ($tool) {
            'ssh' {
                $out = (& $path -V 2>&1 | Out-String)
                if ($out -match 'OpenSSH[_A-Za-z]*_([0-9][0-9.]*p?[0-9]*)') { return $Matches[1] }
            }
            'gpg' {
                $out = (& $path --version 2>&1 | Select-Object -First 1 | Out-String)
                if ($out -match '([0-9]+\.[0-9]+(\.[0-9]+)?)\s*$') { return $Matches[1] }
            }
            '7z' {
                $v = (Get-Item -LiteralPath $path).VersionInfo.ProductVersion
                if ($v) { return ($v -replace '[^0-9.].*$', '') }
                $out = (& $path 2>&1 | Select-Object -First 3 | Out-String)
                if ($out -match '7-Zip[^0-9]*([0-9][0-9.]*)') { return $Matches[1] }
            }
            'openssl' {
                $out = (& $path version 2>&1 | Select-Object -First 1 | Out-String)
                if ($out -match 'OpenSSL ([0-9][0-9.]*)') { return $Matches[1] }
            }
            'git' {
                $out = (& $path --version 2>&1 | Out-String)
                if ($out -match 'version ([0-9][0-9.]*)') { return $Matches[1].TrimEnd('.') }
            }
        }
    } catch { }
    return ''
}

function Test-VersionLess([string]$a, [string]$b) {
    $x = @(($a -replace '[^0-9]+', ' ').Trim() -split ' ' | Where-Object { $_ -ne '' } | ForEach-Object { [int]$_ })
    $y = @(($b -replace '[^0-9]+', ' ').Trim() -split ' ' | Where-Object { $_ -ne '' } | ForEach-Object { [int]$_ })
    $n = [Math]::Max($x.Count, $y.Count)
    for ($i = 0; $i -lt $n; $i++) {
        $p = 0; $q = 0
        if ($i -lt $x.Count) { $p = $x[$i] }
        if ($i -lt $y.Count) { $q = $y[$i] }
        if ($p -lt $q) { return $true }
        if ($p -gt $q) { return $false }
    }
    return $false
}

# name | minimum | tested | why | winget package that provides it
$tools = @(
    @{ Name = 'ssh'; Min = '7.6'; Why = 'connect to the router (OpenSSH client)'; Pkg = 'Git.Git' },
    @{ Name = 'scp'; Min = ''; Why = 'copy the package and the install scripts into /tmp of the router'; Pkg = 'Git.Git' },
    @{ Name = 'ssh-keyscan'; Min = ''; Why = 'read the host key the router offers, to compare it before the first connection'; Pkg = 'Git.Git' },
    @{ Name = 'git-bash'; Min = '2.30'; Why = 'Git Bash: one shell in which every Linux-form command of the guide works (sha256sum, sed, gpg)'; Pkg = 'Git.Git' },
    @{ Name = 'tar'; Min = ''; Why = 'unpack the source archive with the install scripts (built into Windows 10 1803+)'; Pkg = '' },
    @{ Name = 'curl'; Min = ''; Why = 'download the release files over HTTPS (built into Windows 10 1803+; Invoke-WebRequest also works)'; Pkg = '' },
    @{ Name = '7z'; Min = '9.20'; Why = 'encrypt the router backup with AES-256 (the password is typed by you)'; Pkg = '7zip.7zip' },
    @{ Name = 'openssl'; Min = '3.0'; Why = 'check the usign signature of the release on this computer (install-all; Git for Windows has it)'; Pkg = 'Git.Git' },
    @{ Name = 'gpg'; Min = '2.2.7'; Why = 'second way to encrypt the router backup with AES-256 (Git Bash: gpg --symmetric)'; Pkg = 'Git.Git' }
)
$pkgInfo = @{
    'Git.Git'   = 'Git for Windows (winget id Git.Git, publisher The Git Development Community, https://git-scm.com/download/win, GNU GPL v2)'
    '7zip.7zip' = '7-Zip (winget id 7zip.7zip, publisher Igor Pavlov, https://www.7-zip.org/download.html, GNU LGPL)'
}
$required = @('ssh', 'scp', 'ssh-keyscan', 'tar', 'curl')

function Get-ToolPath([string]$name) {
    switch ($name) {
        '7z' { if (Test-Path -LiteralPath $sevenZip -PathType Leaf) { return $sevenZip }; return (Find-Tool '7z') }
        'git-bash' { if (Test-Path -LiteralPath $gitBash -PathType Leaf) { return $gitBash }; return $null }
        'openssl' { $o = Join-Path $gitUsr 'openssl.exe'; if (Test-Path -LiteralPath $o -PathType Leaf) { return $o }; return (Find-Tool 'openssl') }
        'gpg' { $g = Join-Path $gitUsr 'gpg.exe'; if (Test-Path -LiteralPath $g -PathType Leaf) { return $g }; return (Find-Tool 'gpg') }
        default { return (Find-Tool $name) }
    }
}

function Invoke-CheckAll {
    $result = @{ Missing = @(); Old = @(); Paths = @{} }
    foreach ($t in $tools) {
        $path = Get-ToolPath $t.Name
        if (-not $path) {
            $minText = ''
            if ($t.Min) { $minText = " (minimum $($t.Min))" }
            Say ("MISS  {0}{1} - {2}" -f $t.Name, $minText, $t.Why)
            $result.Missing += $t.Name
            continue
        }
        $result.Paths[$t.Name] = $path
        $verTool = $t.Name
        $verPath = $path
        if ($t.Name -eq 'git-bash') {
            $verTool = 'git'; $verPath = Join-Path $pf 'Git\cmd\git.exe'
            if (-not (Test-Path -LiteralPath $verPath -PathType Leaf)) { $verPath = $null }
        }
        $ver = ''
        if ($verPath) { $ver = Get-VersionText $verTool $verPath }
        if ($t.Min -and $ver -and (Test-VersionLess $ver $t.Min)) {
            Say ("OLD   {0} {1} is older than the minimum {2} - {3}" -f $t.Name, $ver, $t.Min, $t.Why)
            $result.Old += $t.Name
            continue
        }
        $line = "OK    $($t.Name)"
        if ($ver) { $line += " $ver" }
        if ($t.Min) { $line += " (minimum $($t.Min))" }
        Say ("{0} - {1} [{2}]" -f $line, $t.Why, $path)
    }
    $script:state = $result
}

function Test-Ready($state) {
    foreach ($r in $required) { if ($state.Missing -contains $r -or $state.Old -contains $r) { return $false } }
    $enc = ($state.Paths.ContainsKey('7z') -and -not ($state.Old -contains '7z')) -or ($state.Paths.ContainsKey('gpg') -and -not ($state.Old -contains 'gpg'))
    return [bool]$enc
}

$osText = 'Windows'
try { $osText = (Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).Caption + ' ' + [Environment]::OSVersion.Version.ToString() } catch { }
Say "== HomenS.AI Auto VPN: computer prerequisites ($osText) =="
Invoke-CheckAll

$todo = @($state.Missing + $state.Old | Where-Object { $_ })
$winget = Get-Command winget -ErrorAction SilentlyContinue | Select-Object -First 1
if ($todo.Count -gt 0) {
    $plan = [ordered]@{}
    foreach ($name in $todo) {
        $t = $tools | Where-Object { $_.Name -eq $name } | Select-Object -First 1
        if (-not $t.Pkg) { continue }
        $mode = 'install'
        if ($state.Old -contains $name) { $mode = 'upgrade' }
        if (-not $plan.Contains($t.Pkg)) { $plan[$t.Pkg] = @{ Mode = $mode; For = @() } }
        if ($mode -eq 'upgrade') { $plan[$t.Pkg].Mode = 'upgrade' }
        $plan[$t.Pkg].For += $name
    }
    foreach ($name in $todo) {
        if ($name -eq 'tar' -or $name -eq 'curl') {
            Say "FIX   $name is part of Windows 10 1803 or newer: update Windows (Settings -> Windows Update); Git Bash also has $name"
        }
    }
    if ($plan.Count -eq 0) {
        # nothing winget can provide
    } elseif ($Check) {
        foreach ($k in $plan.Keys) { Say ("PLAN  (-Check: nothing changed) {0} {1} - for {2}" -f $plan[$k].Mode, $pkgInfo[$k], ($plan[$k].For -join ', ')) }
        Say "FIX   run the script without -Check to install or update them with winget"
    } elseif (-not $winget) {
        foreach ($k in $plan.Keys) { Say ("FIX   winget is not available: download and install {0} yourself from its official page, then run this script again" -f $pkgInfo[$k]) }
        Say "FIX   (winget comes with the App Installer from the Microsoft Store: https://apps.microsoft.com/detail/9NBLGGH4NNS1)"
    } else {
        Say "PLAN  from the official winget source (https://github.com/microsoft/winget-pkgs) with winget:"
        foreach ($k in $plan.Keys) { Say ("PLAN  {0} {1} - for {2}" -f $plan[$k].Mode, $pkgInfo[$k], ($plan[$k].For -join ', ')) }
        Say "INFO  installing accepts the free license named above and the winget source terms; Windows may ask for administrator approval"
        foreach ($k in $plan.Keys) {
            $verb = 'install'
            if ($plan[$k].Mode -eq 'upgrade') { $verb = 'upgrade' }
            $wingetArgs = @($verb, '--id', $k, '--exact', '--source', 'winget', '--silent', '--accept-package-agreements', '--accept-source-agreements')
            Say ("RUN   winget {0}" -f ($wingetArgs -join ' '))
            & $winget.Source @wingetArgs
            if ($LASTEXITCODE -ne 0) { Say ("WARN  winget {0} {1} ended with code {2}" -f $verb, $k, $LASTEXITCODE) }
        }
        Say "== check again =="
        Invoke-CheckAll
    }
}

if ($state.Paths.ContainsKey('7z')) {
    Say ('BACKUP-ENCRYPT  & "{0}" a -p -mhe=on router-backup.7z router-backup.tar.gz   (7-Zip AES-256; you type the password)' -f $state.Paths['7z'])
}
if ($state.Paths.ContainsKey('git-bash') -and $state.Paths.ContainsKey('gpg')) {
    Say 'BACKUP-ENCRYPT  (Git Bash) gpg --symmetric --cipher-algo AES256 router-backup.tar.gz   (GnuPG AES-256; you type the password)'
}
if ($state.Paths.ContainsKey('ssh')) {
    Say ('SSH  {0}' -f $state.Paths['ssh'])
}
if (Test-Ready $state) {
    Say '== RESULT: READY =='
    exit 0
}
if (-not ($state.Paths.ContainsKey('7z') -or $state.Paths.ContainsKey('gpg'))) {
    Say 'FIX   ARCHIVER-MISSING: neither 7-Zip nor GnuPG (Git for Windows) is installed; the router backup cannot be encrypted (keep it only on an encrypted disk)'
}
Say '== RESULT: NOT READY (PC-PREREQUISITES-NOT-READY) =='
exit 1
