[CmdletBinding()]
param(
    [switch] $NoPathUpdate,
    [switch] $Yes
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Prompts are for people. Without a terminal, only the user PATH is updated.
$canAsk = -not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected

function Confirm-Edit([string] $Question) {
    if ($Yes) { return $true }
    if (-not $canAsk) { return $false }
    return (Read-Host "$Question [Y/n]") -match '^\s*([Yy].*)?$'
}

function Test-ProfileScripts {
    # A profile that the saved execution policy blocks would show an error in every
    # new window. The policy of this process can differ, so it is left out.
    $policy = @('MachinePolicy', 'UserPolicy', 'CurrentUser', 'LocalMachine') |
        ForEach-Object { Get-ExecutionPolicy -Scope $_ } | Where-Object { $_ -ne 'Undefined' } | Select-Object -First 1
    if (-not $policy) { $policy = if ($PSVersionTable.PSVersion.Major -ge 6) { 'RemoteSigned' } else { 'Restricted' } }
    return @('Restricted', 'AllSigned') -notcontains [string] $policy
}

function Update-Profile([string] $InstallDirectory) {
    $path = $PROFILE.CurrentUserAllHosts
    $existing = if ([IO.File]::Exists($path)) { [IO.File]::ReadAllText($path) } else { '' }
    $quoted = { param([string] $Name) "'" + (Join-Path $InstallDirectory $Name).Replace("'", "''") + "'" }
    $lines = @()
    if (-not $existing.Contains('switch-completion.ps1')) { $lines += '. ' + (& $quoted 'switch-completion.ps1') }
    if ($existing -notmatch 'codex-switch(\.ps1)?''?\s+shell-init' -and
        (-not $canAsk -or (Confirm-Edit 'Should plain codex use the account you select?'))) {
        $lines += 'Invoke-Expression (& ' + (& $quoted 'codex-switch.ps1') + ' shell-init | Out-String)'
    }
    if (-not $lines) { [Console]::Out.WriteLine('PowerShell is already set up in {0}', $path); return }
    [Console]::Out.WriteLine("`nTo finish the setup, this goes at the end of {0}:`n", $path)
    foreach ($line in $lines) { [Console]::Out.WriteLine('    ' + $line) }
    [Console]::Out.WriteLine('')
    if (Confirm-Edit 'Add it now?') {
        [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $path))
        $newline = [Environment]::NewLine
        [IO.File]::AppendAllText($path, $newline + '# codex-switch' + $newline + ($lines -join $newline) + $newline)
        [Console]::Out.WriteLine('Updated {0}. Open a new PowerShell window to use it.', $path)
    }
    else { [Console]::Out.WriteLine('Left {0} unchanged.', $path) }
}

function Get-NormalizedPath {
    param([string] $Path)

    $fullPath = [IO.Path]::GetFullPath($Path)
    $root = [IO.Path]::GetPathRoot($fullPath)
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals($fullPath, $root)) {
        $fullPath = $fullPath.TrimEnd([char[]] @('\', '/'))
    }
    return $fullPath
}

try {
    if (-not [string]::IsNullOrWhiteSpace($env:CODEX_SWITCH_INSTALL_DIR)) {
        $installDirectory = $env:CODEX_SWITCH_INSTALL_DIR
    }
    else {
        if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
            throw 'LOCALAPPDATA must be set to an absolute path'
        }
        $installDirectory = Join-Path $env:LOCALAPPDATA 'Programs\codex-switch\bin'
    }

    if (-not [IO.Path]::IsPathRooted($installDirectory)) {
        throw 'the install directory must be an absolute path'
    }
    $installDirectory = Get-NormalizedPath $installDirectory
    [void] [IO.Directory]::CreateDirectory($installDirectory)

    $fileNames = @('switch-ui.py', 'switch-completion.ps1', 'codex-switch-migrate.py', 'codex-switch-diagnose.py', 'codex-switch-dashboard.py',
        'codex-switch-resume.py', 'codex-switch-menu.py', 'codex-switch.ps1', 'codex-switch.cmd')
    foreach ($fileName in $fileNames) {
        if (-not [IO.File]::Exists((Join-Path (Join-Path $PSScriptRoot 'bin') $fileName))) {
            throw "missing installation source: $fileName"
        }
    }
    foreach ($fileName in $fileNames) {
        $source = Join-Path (Join-Path $PSScriptRoot 'bin') $fileName
        $destination = Join-Path $installDirectory $fileName
        $temporary = Join-Path $installDirectory ('.{0}.install.{1}.tmp' -f $fileName, [Guid]::NewGuid().ToString('N'))
        $backup = Join-Path $installDirectory ('.{0}.install-backup.{1}.tmp' -f $fileName, [Guid]::NewGuid().ToString('N'))
        try {
            [IO.File]::Copy($source, $temporary, $false)
            # Copies from a downloaded archive would otherwise stay blocked as untrusted.
            Unblock-File -LiteralPath $temporary -ErrorAction SilentlyContinue
            if ([IO.File]::Exists($destination)) {
                [IO.File]::Replace($temporary, $destination, $backup)
            }
            else {
                [IO.File]::Move($temporary, $destination)
            }
        }
        finally {
            if ([IO.File]::Exists($temporary)) {
                [IO.File]::Delete($temporary)
            }
            if ([IO.File]::Exists($backup)) {
                [IO.File]::Delete($backup)
            }
        }
    }

    $pathChanged = $false
    if (-not $NoPathUpdate) {
        $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
        $normalizedInstallDirectory = Get-NormalizedPath $installDirectory
        $pathEntries = @($userPath -split ';' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        $alreadyPresent = $false
        foreach ($entry in $pathEntries) {
            try {
                if ([StringComparer]::OrdinalIgnoreCase.Equals((Get-NormalizedPath $entry), $normalizedInstallDirectory)) {
                    $alreadyPresent = $true
                    break
                }
            }
            catch {
                # Preserve malformed or expandable existing PATH entries unchanged.
            }
        }
        if (-not $alreadyPresent -and (-not $canAsk -or (Confirm-Edit "Add $installDirectory to your user PATH?"))) {
            $updatedUserPath = (($pathEntries + $installDirectory) -join ';')
            [Environment]::SetEnvironmentVariable('Path', $updatedUserPath, 'User')
            $pathChanged = $true
        }
    }

    [Console]::Out.WriteLine('Installed codex-switch to {0}', $installDirectory)
    if ($pathChanged) {
        [Console]::Out.WriteLine('Added the install directory to your user PATH. Open a new terminal before running codex-switch.')
    }
    elseif ($NoPathUpdate -or -not $alreadyPresent) {
        [Console]::Out.WriteLine('PATH was not changed. Add the install directory to PATH to run codex-switch by name.')
    }
    $python = @('python3', 'python') | Where-Object {
        try { & $_ -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>$null | Out-Null; $LASTEXITCODE -eq 0 } catch { $false }
    }
    if (-not $python) { [Console]::Out.WriteLine('Python 3.9 or later was not found. The menu, resume and quota checks need it.') }
    if (Test-ProfileScripts) { Update-Profile $installDirectory }
    else { [Console]::Out.WriteLine('Your execution policy blocks PowerShell profiles, so Tab completion was not set up.') }
    [Console]::Out.WriteLine('Ready. Run codex-switch to open the menu. The Claude Code companion needs macOS, Linux or WSL.')
}
catch {
    [Console]::Error.WriteLine('install.ps1: {0}', $_.Exception.Message)
    exit 1
}
