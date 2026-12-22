# There is deliberately no param block: PowerShell would then keep "--" and
# flags such as -d or -c for itself instead of passing them on.
$CommandArguments = @($args | ForEach-Object { [string] $_ })

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Write-Usage {
@'
Usage: codex-switch                      (menu: switch, resume, sign in, quota)
       codex-switch <profile>
       codex-switch switch <profile>
       codex-switch continue [<id>] [--fork] [--cwd <folder>] [--all]
       codex-switch next
       codex-switch auto
       codex-switch run [<profile>] [codex arguments...]
       codex-switch resume [<profile>] [<id>] [--search <text>] [--list | --json | --last]
                           [--all] [--fork] [--cwd <folder>] ['--' codex arguments...]
       codex-switch add <profile>
       codex-switch login <profile> [codex login arguments...]
       codex-switch login <profile> --expect-domain <domain> [codex login arguments...]
       codex-switch auth <profile> [codex login arguments...]
       codex-switch logout <profile>
       codex-switch status [<profile>]
       codex-switch dashboard [--json] [--watch | --refresh-auth] [<profile>]
       codex-switch home [--json] [--watch] [<profile>]
       codex-switch remove <profile>
       codex-switch list
       codex-switch current
       codex-switch shell-init
       codex-switch --help
'@
}

function Enable-CodexInCurrentPowerShell {
    # A PowerShell process opened before shell-init was installed will still
    # resolve `codex` to the npm shim. A direct .ps1 switch can repair that
    # process immediately without changing another running Codex session.
    $launcher = (Join-Path $PSScriptRoot 'codex-switch.ps1').Replace("'", "''")
    Set-Item -Path Function:\global:codex -Value ([scriptblock]::Create("& '$launcher' run '--' @args"))
}

function Stop-WithError([string] $Message, [int] $ExitCode = 1) {
    [Console]::Error.WriteLine('codex-switch: {0}', $Message)
    exit $ExitCode
}

function Test-ValidProfileName([AllowNull()][AllowEmptyString()][string] $Name) {
    if ([string]::IsNullOrEmpty($Name) -or $Name -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$' -or $Name.EndsWith('.')) { return $false }
    return @('add','auth','auto','continue','current','dashboard','help','home','list','login','logout','next','remove','resume','run','shell-init','status','switch') -notcontains $Name.ToLowerInvariant()
}

function Get-Python([string] $Purpose) {
    if ($env:CODEX_SWITCH_PYTHON) { return $env:CODEX_SWITCH_PYTHON }
    foreach ($found in @(Get-Command python3, python -All -CommandType Application -ErrorAction SilentlyContinue)) {
        if ($found.Source -match '[\\/]WindowsApps[\\/]') {
            # This is Python from the Microsoft Store, or only a placeholder that advertises it.
            try { & $found.Source -c 'pass' 2>$null | Out-Null; if ($LASTEXITCODE -ne 0) { continue } } catch { continue }
        }
        return $found.Source
    }
    if ($Purpose) { Stop-WithError "Python 3 is required for $Purpose" }
    return $null
}

function Get-CodexBinary { if ($env:CODEX_SWITCH_CODEX_BIN) { return $env:CODEX_SWITCH_CODEX_BIN }; return 'codex' }

function Test-Interactive {
    # Prompts are for people: never in scripts, pipes or CI logs.
    return -not [Console]::IsInputRedirected -and -not [Console]::IsOutputRedirected
}

function Get-SelectedProfile {
    if ([IO.File]::Exists($script:ActiveMarker)) { return Read-FirstLine $script:ActiveMarker }
    return $null
}

# Run the shared menu helper in this console. It exits with 199 when there is
# nothing to fix or the fix was declined, and then the caller reports the problem.
function Invoke-MenuHelper([string[]] $HelperArguments) {
    $helper = if ($env:CODEX_SWITCH_MENU_HELPER) { $env:CODEX_SWITCH_MENU_HELPER } else { Join-Path $PSScriptRoot 'codex-switch-menu.py' }
    $script:HelperExitCode = 199
    $python = Get-Python
    if (-not $python -or -not [IO.File]::Exists($helper)) { return }
    $before = Get-SelectedProfile
    & $python $helper $script:ActiveHome (Get-CodexBinary) @HelperArguments
    $script:HelperExitCode = $LASTEXITCODE
    if ((Get-SelectedProfile) -cne $before) { Enable-CodexInCurrentPowerShell }
}

# In a terminal, offer the fix for a problem and run the corrected command in
# place of this one. Returns when nobody can answer or no fix was chosen.
function Invoke-Fix([string] $Problem, [string] $Subject, [string[]] $Command) {
    if (-not (Test-Interactive)) { return }
    Invoke-MenuHelper (@('fix', $Problem, $Subject) + $Command)
    if ($script:HelperExitCode -ne 199) { exit $script:HelperExitCode }
}

# What a mistyped name probably meant, such as " Did you mean work?"
function Get-Suggestion([string[]] $SuggestArguments) {
    try { return [string] (Invoke-MenuHelper (@('suggest') + $SuggestArguments) 2>$null | Select-Object -First 1) } catch { return '' }
}

function Assert-ProfileName([string] $Name) {
    if (-not (Test-ValidProfileName $Name)) { Stop-WithError "invalid profile name: $Name (use letters, numbers, dots, underscores or hyphens, and no command name)" 64 }
}

# The accounts to choose from, for messages such as "logout requires exactly one profile: gig, work".
function Get-AccountList {
    $names = @(Get-ProfileDirectories | ForEach-Object { $_.Name.Substring((Split-Path -Leaf $script:ActiveHome).Length + 1) })
    if ($names.Count) { return ': ' + ($names -join ', ') }
    return ''
}

function Test-UsableAuth([string] $Path) {
    try { return [IO.File]::Exists($Path) -and ([IO.FileInfo] $Path).Length -gt 0 } catch { return $false }
}

function Read-FirstLine([string] $Path) {
    $reader = [IO.File]::OpenText($Path)
    try { return $reader.ReadLine() }
    finally { $reader.Dispose() }
}

function Assert-Auth([string] $Path, [string] $Profile, [string[]] $Command) {
    if (Test-UsableAuth $Path) { return }
    if ($Command) { Invoke-Fix 'signed-out' $Profile $Command }
    Stop-WithError "profile is not signed in: $Profile (run: codex-switch login $Profile)"
}

function Assert-ProfileExists([string] $ProfileHome, [string] $Profile, [string[]] $Command) {
    if ([IO.Directory]::Exists($ProfileHome)) { return }
    Invoke-Fix 'unknown' $Profile $Command
    $hint = if ($Command.Count -eq 1) { Get-Suggestion @($Profile, 'commands') } else { Get-Suggestion @($Profile) }
    Stop-WithError "profile does not exist: $Profile.$hint"
}

# Call this on its own: a captured call would keep the menu from the console.
function Assert-ActiveProfile([int] $ExitCode, [string[]] $Command) {
    if ($script:ActiveProfile -and [IO.Directory]::Exists("$($script:ActiveHome)-$($script:ActiveProfile)")) { return }
    Invoke-Fix 'no-account' '-' $Command
    if ($script:ActiveProfile) { Stop-WithError "profile does not exist: $($script:ActiveProfile)" }
    Stop-WithError 'no active profile; select one with: codex-switch <profile>' $ExitCode
}

function Get-AuthMetadata([string] $Path) {
    try {
        $auth = [IO.File]::ReadAllText($Path) | ConvertFrom-Json
        $mode = [string] $auth.auth_mode
        if ([string]::IsNullOrWhiteSpace($mode)) { throw 'missing auth mode' }
        $identity = $null; $domain = $null; $refreshed = $null
        if ($mode -eq 'chatgpt') {
            $token = [string] $auth.tokens.id_token
            if ([string]::IsNullOrWhiteSpace($token) -or [string]::IsNullOrWhiteSpace([string] $auth.tokens.refresh_token)) { throw 'missing ChatGPT tokens' }
            $parts = $token.Split('.')
            if ($parts.Count -lt 2) { throw 'invalid ID token' }
            $payload = $parts[1].Replace('-', '+').Replace('_', '/')
            $payload = $payload.PadRight($payload.Length + ((4 - $payload.Length % 4) % 4), '=')
            $claims = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payload)) | ConvertFrom-Json
            if ([string]::IsNullOrWhiteSpace([string] $claims.sub)) { throw 'missing account identity' }
            $identity = ([string] $claims.sub) + ':' + ([string] $auth.tokens.account_id)
            $email = [string] $claims.email
            if ($email -match '@([^@]+)$') { $domain = $Matches[1].ToLowerInvariant() }
            $refreshed = [DateTimeOffset]::Parse([string] $auth.last_refresh, [Globalization.CultureInfo]::InvariantCulture)
        }
        return [pscustomobject]@{ Mode = $mode; Identity = $identity; Domain = $domain; Refreshed = $refreshed; Hash = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }
    }
    catch { throw "invalid Codex credentials at $Path" }
}

function Get-ExpectedDomain([string] $ProfileHome) {
    $path = Join-Path $ProfileHome '.codex-switch-expected-domain'
    if (-not [IO.File]::Exists($path)) { return $null }
    $domain = (Read-FirstLine $path).Trim().ToLowerInvariant()
    if ($domain -notmatch '^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$') { throw "invalid expected domain for profile $(Split-Path -Leaf $ProfileHome)" }
    return $domain
}

function Assert-ExpectedDomain([string] $ProfileHome, [string] $AuthPath) {
    $expected = Get-ExpectedDomain $ProfileHome
    if (-not $expected) { return }
    $actual = (Get-AuthMetadata $AuthPath).Domain
    if ($actual -cne $expected) { throw "profile $(Split-Path -Leaf $ProfileHome) has a different account domain; sign in to $expected" }
}

function Set-SecureFileAcl([string] $Path) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $acl = New-Object Security.AccessControl.FileSecurity
    $acl.SetOwner($identity.User)
    $acl.SetGroup($identity.User)
    $acl.SetAccessRuleProtection($true, $false)
    $rule = New-Object -TypeName Security.AccessControl.FileSystemAccessRule -ArgumentList @(
        $identity.User,
        [Security.AccessControl.FileSystemRights]::FullControl,
        [Security.AccessControl.AccessControlType]::Allow
    )
    [void] $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Test-SecureFileAcl([string] $Path) {
    try {
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $acl = Get-Acl -LiteralPath $Path
        if (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid) { return $false }
        $rules = @($acl.GetAccessRules($true, $false, [Security.Principal.SecurityIdentifier]))
        return $rules.Count -eq 1 -and $rules[0].IdentityReference -eq $sid -and
            $rules[0].AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            ($rules[0].FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl
    }
    catch { return $false }
}

function Move-FileAtomically([string] $Temporary, [string] $Destination) {
    if (-not [IO.File]::Exists($Destination)) { [IO.File]::Move($Temporary, $Destination); return }
    if (-not (Test-SecureFileAcl $Destination)) { Set-SecureFileAcl $Destination }
    $backup = "$Destination.codex-switch.$([Guid]::NewGuid().ToString('N')).backup"
    try {
        for ($attempt = 0; $attempt -lt 5; $attempt++) {
            try { [IO.File]::Replace($Temporary, $Destination, $backup); return }
            catch [IO.IOException] {
                if ($attempt -eq 4) { throw "could not replace $Destination after retries: $($_.Exception.Message)" }
                Start-Sleep -Milliseconds 100
            }
        }
    }
    finally { if ([IO.File]::Exists($backup)) { [IO.File]::Delete($backup) } }
}

function Copy-FileAtomically([string] $Source, [string] $Destination) {
    $temporary = "$Destination.codex-switch.$([Guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::Copy($Source, $temporary, $false)
        Set-SecureFileAcl $temporary
        Move-FileAtomically $temporary $Destination
    }
    finally { if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) } }
}

function Restore-FileAtomically([string] $Destination, [byte[]] $Original) {
    if ($null -eq $Original) {
        if ([IO.File]::Exists($Destination)) { [IO.File]::Delete($Destination) }
        return
    }
    $temporary = "$Destination.codex-switch.$([Guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::WriteAllBytes($temporary, $Original)
        Set-SecureFileAcl $temporary
        Move-FileAtomically $temporary $Destination
    }
    finally { if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) } }
}

function Write-ActiveMarker([string] $Value) {
    [void] [IO.Directory]::CreateDirectory($script:ActiveHome)
    $temporary = "$script:ActiveMarker.codex-switch.$([Guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::WriteAllText($temporary, $Value + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))
        Set-SecureFileAcl $temporary
        Move-FileAtomically $temporary $script:ActiveMarker
    }
    finally { if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) } }
}

function Get-ProfileDirectories {
    $parent = Split-Path -Parent $script:ActiveHome
    $leaf = Split-Path -Leaf $script:ActiveHome
    $prefix = $leaf + '-'
    if (-not [IO.Directory]::Exists($parent)) { return @() }
    return @(Get-ChildItem -LiteralPath $parent -Directory -Force | Where-Object {
        $_.Attributes -notmatch 'ReparsePoint' -and
        $_.Name.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) -and
        (Test-ValidProfileName $_.Name.Substring($prefix.Length))
    })
}

function Merge-Directory([string] $Source, [string] $Destination) {
    if (-not [IO.Directory]::Exists($Source)) { return }
    foreach ($file in Get-ChildItem -LiteralPath $Source -File -Recurse -Force) {
        $relative = $file.FullName.Substring($Source.Length).TrimStart([char[]] @('\','/'))
        $target = Join-Path $Destination $relative
        [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $target))
        if (-not [IO.File]::Exists($target) -or $file.LastWriteTimeUtc -gt ([IO.FileInfo] $target).LastWriteTimeUtc) {
            [IO.File]::Copy($file.FullName, $target, $true)
        }
    }
}

function Add-DirectoryJunction([string] $Path, [string] $Target, [string] $Profile) {
    if (Test-Path -LiteralPath $Path) {
        $item = Get-Item -LiteralPath $Path -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            if (@($item.Target) -contains $Target) { return }
            Stop-WithError "managed session path points somewhere unexpected: $Path"
        }
        $legacy = Join-Path $script:ActiveHome ".codex-switch-legacy-state\$Profile\$($item.Name)"
        [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $legacy))
        Merge-Directory $Path $Target
        if (-not (Test-Path -LiteralPath $legacy)) { Move-Item -LiteralPath $Path -Destination $legacy }
        else { Move-Item -LiteralPath $Path -Destination ($legacy + '.duplicate.' + [Guid]::NewGuid().ToString('N')) }
    }
    [void] [IO.Directory]::CreateDirectory($Target)
    [void] (New-Item -ItemType Junction -Path $Path -Target $Target)
}

function Add-SharedFile([string] $Path, [string] $Target, [string] $Profile) {
    if (-not [IO.File]::Exists($Target)) {
        [IO.File]::WriteAllText($Target, '', (New-Object Text.UTF8Encoding($false)))
        Set-SecureFileAcl $Target
    }
    if (Test-Path -LiteralPath $Path) {
        $item = Get-Item -LiteralPath $Path -Force
        $linkType = $item.PSObject.Properties['LinkType']
        if ($linkType -and @('HardLink','SymbolicLink') -contains $linkType.Value) { return }
        $legacy = Join-Path $script:ActiveHome ".codex-switch-legacy-state\$Profile\$($item.Name)"
        [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $legacy))
        $existing = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        foreach ($line in [IO.File]::ReadLines($Target)) { [void] $existing.Add($line) }
        $writer = [IO.File]::AppendText($Target)
        try { foreach ($line in [IO.File]::ReadLines($Path)) { if ($existing.Add($line)) { $writer.WriteLine($line) } } }
        finally { $writer.Dispose() }
        if (-not (Test-Path -LiteralPath $legacy)) { Move-Item -LiteralPath $Path -Destination $legacy }
        else { Move-Item -LiteralPath $Path -Destination ($legacy + '.duplicate.' + [Guid]::NewGuid().ToString('N')) }
    }
    try { [void] (New-Item -ItemType HardLink -Path $Path -Target $Target) }
    catch { [void] (New-Item -ItemType SymbolicLink -Path $Path -Target $Target) }
}

function Invoke-SqliteMigration {
    $needed = $false
    foreach ($directory in Get-ProfileDirectories) {
        $profile = $directory.Name.Substring((Split-Path -Leaf $script:ActiveHome).Length + 1)
        $marker = Join-Path $script:ActiveHome ".codex-switch-legacy-state\$profile\sqlite\.merged-v1"
        if (Test-Path -LiteralPath $marker) { continue }
        foreach ($name in @('state_5.sqlite','thread_history_1.sqlite','goals_1.sqlite','queue_1.sqlite','memories_1.sqlite','logs_2.sqlite','agent_message_board_1.sqlite')) {
            if ([IO.File]::Exists((Join-Path $directory.FullName $name))) { $needed = $true; break }
        }
    }
    if (-not $needed) { return }
    $helper = if ($env:CODEX_SWITCH_MIGRATION_HELPER) { $env:CODEX_SWITCH_MIGRATION_HELPER } else { Join-Path $PSScriptRoot 'codex-switch-migrate.py' }
    if (-not [IO.File]::Exists($helper)) { Stop-WithError "could not find SQLite migration helper: $helper" }
    if (-not $env:CODEX_SWITCH_PYTHON -and (Get-Command py -ErrorAction SilentlyContinue)) { $python = 'py'; $prefix = @('-3') }
    else { $python = Get-Python 'merging existing profile session metadata, once'; $prefix = @() }
    & $python @prefix $helper '--active-home' $script:ActiveHome
    if ($LASTEXITCODE -ne 0) { Stop-WithError 'legacy profile session metadata could not be migrated; close running Codex sessions and retry' }
}

function Backup-UnassignedLegacyAuth([string] $CentralAuth) {
    $unassigned = Join-Path $script:ActiveHome '.codex-switch-legacy-state\unassigned\auth.json.pre-isolation'
    [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $unassigned))
    if ([IO.File]::Exists($unassigned)) { $unassigned += '.' + [Guid]::NewGuid().ToString('N') }
    Copy-FileAtomically $CentralAuth $unassigned
    [Console]::Error.WriteLine('codex-switch: saved the unattributed legacy login at {0}', $unassigned)
}

function Migrate-LegacyAuth {
    $marker = Join-Path $script:ActiveHome '.codex-switch-auth-isolation-v1'
    if ([IO.File]::Exists($marker)) { return }
    $centralAuth = Join-Path $script:ActiveHome 'auth.json'
    if ((Test-UsableAuth $centralAuth) -and -not $script:ActiveProfile) {
        Backup-UnassignedLegacyAuth $centralAuth
    }
    elseif ((Test-UsableAuth $centralAuth) -and $script:ActiveProfile) {
        $profileHome = "$($script:ActiveHome)-$($script:ActiveProfile)"
        $profileAuth = Join-Path $profileHome 'auth.json'
        if (-not (Test-UsableAuth $profileAuth)) {
            Backup-UnassignedLegacyAuth $centralAuth
            [Console]::Error.WriteLine('codex-switch: sign in to the selected profile explicitly')
        }
        else {
            $backup = Join-Path $script:ActiveHome ".codex-switch-legacy-state\$($script:ActiveProfile)\auth.json.pre-isolation"
            [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $backup))
            if (-not [IO.File]::Exists($backup)) { Copy-FileAtomically $profileAuth $backup }
            $live = Get-AuthMetadata $centralAuth
            $saved = Get-AuthMetadata $profileAuth
            if ($live.Mode -cne $saved.Mode -or $live.Identity -cne $saved.Identity) {
                throw 'the live account differs from its marked profile; recovery requires an explicit account assignment'
            }
            if ($live.Hash -cne $saved.Hash) {
                if ($live.Mode -eq 'chatgpt' -and $live.Refreshed -gt $saved.Refreshed) { Copy-FileAtomically $centralAuth $profileAuth }
                elseif ($live.Mode -eq 'chatgpt' -and $saved.Refreshed -gt $live.Refreshed) { }
                else { throw 'live and saved credentials conflict at the same refresh time' }
            }
        }
    }
    [IO.File]::WriteAllText($marker, "complete`n", (New-Object Text.UTF8Encoding($false)))
    Set-SecureFileAcl $marker
}

function Sync-SharedConfig([string] $ProfileHome, [string] $Profile) {
    $source = Join-Path $script:ActiveHome 'config.toml'
    if (-not [IO.File]::Exists($source)) { return }
    $destination = Join-Path $ProfileHome 'config.toml'
    $marker = Join-Path $ProfileHome '.codex-switch-config-shared-v1'
    if (-not [IO.File]::Exists($marker)) {
        if ([IO.File]::Exists($destination)) {
            $legacy = Join-Path $script:ActiveHome ".codex-switch-legacy-state\$Profile\config.toml"
            [void] [IO.Directory]::CreateDirectory((Split-Path -Parent $legacy))
            if (-not [IO.File]::Exists($legacy)) { [IO.File]::Copy($destination, $legacy) }
        }
        [IO.File]::WriteAllText($marker, "shared`n", (New-Object Text.UTF8Encoding($false)))
        Set-SecureFileAcl $marker
    }
    if (-not [IO.File]::Exists($destination) -or (Get-FileHash -LiteralPath $source).Hash -cne (Get-FileHash -LiteralPath $destination).Hash) {
        Copy-FileAtomically $source $destination
    }
}

function Prepare-Profile([string] $Profile) {
    $profileHome = "$($script:ActiveHome)-$Profile"
    [void] [IO.Directory]::CreateDirectory($profileHome)
    Invoke-SqliteMigration
    foreach ($directory in Get-ProfileDirectories) {
        $nameForDirectory = $directory.Name.Substring((Split-Path -Leaf $script:ActiveHome).Length + 1)
        foreach ($name in @('sessions','archived_sessions','thread-writer-locks')) {
            Add-DirectoryJunction (Join-Path $directory.FullName $name) (Join-Path $script:ActiveHome $name) $nameForDirectory
        }
        foreach ($name in @('history.jsonl','session_index.jsonl','transcription-history.jsonl')) {
            Add-SharedFile (Join-Path $directory.FullName $name) (Join-Path $script:ActiveHome $name) $nameForDirectory
        }
        foreach ($name in @('skills','plugins','packages')) {
            $target = Join-Path $script:ActiveHome $name
            if (Test-Path -LiteralPath $target) { Add-DirectoryJunction (Join-Path $directory.FullName $name) $target $nameForDirectory }
        }
        Sync-SharedConfig $directory.FullName $nameForDirectory
    }
    return $profileHome
}

function Test-SharedResumeArguments([string[]] $Arguments) {
    if (-not $Arguments -or $Arguments[0] -ne 'resume') { return $false }
    foreach ($argument in @($Arguments | Select-Object -Skip 1)) {
        if ($argument -notin @('--all','--last')) { return $false }
    }
    return $true
}

function Invoke-SharedResume([string] $Profile, [string[]] $Arguments) {
    $profileHome = Prepare-Profile $Profile
    Assert-Auth (Join-Path $profileHome 'auth.json') $Profile
    Assert-ExpectedDomain $profileHome (Join-Path $profileHome 'auth.json')
    $helper = if ($env:CODEX_SWITCH_RESUME_HELPER) { $env:CODEX_SWITCH_RESUME_HELPER } else { Join-Path $PSScriptRoot 'codex-switch-resume.py' }
    if (-not [IO.File]::Exists($helper)) { Stop-WithError "could not find shared conversation helper: $helper" }
    $python = Get-Python 'shared conversation search'
    & $python $helper --active-home $script:ActiveHome --profile $Profile --codex-bin (Get-CodexBinary) @Arguments
    $script:LastCodexExitCode = $LASTEXITCODE
}

function Invoke-Dashboard([string[]] $Arguments) {
    $helper = Join-Path $PSScriptRoot 'codex-switch-dashboard.py'
    if (-not [IO.File]::Exists($helper)) { Stop-WithError "could not find dashboard helper: $helper" }
    $python = Get-Python 'the profile dashboard and quota rotation'
    & $python $helper --home-dir (Split-Path -Parent $script:ActiveHome) --codex-bin (Get-CodexBinary) @Arguments
    $script:HelperExitCode = $LASTEXITCODE
}

# Suggest what can follow the given words, as "value<TAB>description" lines.
function Write-Completions([string[]] $Words) {
    $current = if ($Words.Count) { $Words[-1] } else { '' }
    $names = @(Get-ProfileDirectories | ForEach-Object { $_.Name.Substring((Split-Path -Leaf $script:ActiveHome).Length + 1) + "`taccount" })
    if ($Words.Count -le 1) {
        @("continue`tafter a limit: move to the best account and reopen the last conversation", "resume`tsearch and resume local conversations",
          "switch`tselect an account", "next`tselect the account with the most quota left", "dashboard`tshow the quota of every account",
          "run`trun Codex as an account without selecting it", "login`tsign in to an account", "list`tlist accounts",
          "current`tprint the active account", "status`tcheck an account's login", "add`tcreate an account without signing in",
          "logout`tsign out of an account", "remove`tdelete an account from this computer") + $names
        return
    }
    if ($current -notlike '-*') {
        if ($Words.Count -eq 2 -and @('switch','run','resume','login','auth','logout','remove','status','dashboard','home') -contains $Words[0]) { $names }
        return
    }
    switch ($Words[0]) {
        'resume' {
            "--last`tresume this folder's newest conversation"; "--search`tmatch titles, folders and IDs"; "--all`twith --last, take the newest from any folder"
            "--fork`tcontinue in a copy with a new ID"; "--cwd`trun in another folder"; "--list`tprint matches"; "--json`tprint matches as JSON"
        }
        'continue' { "--fork`tcontinue in a copy with a new ID"; "--cwd`trun in another folder"; "--all`ttake the newest conversation from any folder" }
        { $_ -in @('dashboard','home') } { "--watch`trefresh every few seconds"; "--refresh`tignore cached quota"; "--refresh-auth`trenew saved logins"; "--json`tprint JSON" }
        { $_ -in @('next','auto') } { "--json`tprint JSON" }
        { $_ -in @('login','auth') } { "--device-auth`tsign in from another device"; "--expect-domain`tlock the account to an email domain" }
    }
}

function Invoke-CodexAtHome([string] $CodexHome, [string[]] $Arguments, [switch] $NoDaemon, [switch] $DisableHooks) {
    $codex = Get-CodexBinary
    $codexCommand = Get-Command $codex -All -ErrorAction SilentlyContinue | Where-Object { $_.CommandType -in @('Application','ExternalScript') } | Select-Object -First 1
    if (-not $codexCommand) { Stop-WithError "could not find Codex executable: $codex (install it with: npm install -g @openai/codex)" }
    $oldHome = $env:CODEX_HOME; $oldSqliteHome = $env:CODEX_SQLITE_HOME
    $authVariables = @('OPENAI_API_KEY','CODEX_API_KEY','CODEX_ACCESS_TOKEN','OPENAI_IDENTITY_TOKEN_FILE','OPENAI_FEDERATION_RULE_ID')
    $oldAuthVariables = @{}
    try {
        $env:CODEX_HOME = $CodexHome
        $env:CODEX_SQLITE_HOME = $script:ActiveHome
        foreach ($name in $authVariables) {
            $oldAuthVariables[$name] = [Environment]::GetEnvironmentVariable($name)
            Remove-Item -Path ('Env:' + $name) -ErrorAction SilentlyContinue
        }
        $flags = @()
        if ($NoDaemon) { $flags += '--no-daemon' }
        if ($DisableHooks) { $flags += @('--disable','hooks') }
        $global:LASTEXITCODE = 0
        # Preserve deliberate cross-profile local resumes without changing
        # creator metadata or the selected profile's credential store.
        & $codexCommand.Source '-c' 'cli_auth_credentials_store="file"' '-c' 'features.cli_resume_account_check=false' @flags @Arguments
        $script:LastCodexExitCode = $LASTEXITCODE
    }
    finally {
        $env:CODEX_HOME = $oldHome; $env:CODEX_SQLITE_HOME = $oldSqliteHome
        foreach ($name in $authVariables) {
            if ($null -eq $oldAuthVariables[$name]) { Remove-Item -Path ('Env:' + $name) -ErrorAction SilentlyContinue }
            else { [Environment]::SetEnvironmentVariable($name, $oldAuthVariables[$name]) }
        }
        $authPath = Join-Path $CodexHome 'auth.json'
        if ([IO.File]::Exists($authPath) -and -not (Test-SecureFileAcl $authPath)) { Set-SecureFileAcl $authPath }
    }
}

function Invoke-Codex([string] $Profile, [string[]] $Arguments, [switch] $NoDaemon, [switch] $DisableHooks) {
    $profileHome = Prepare-Profile $Profile
    Invoke-CodexAtHome $profileHome $Arguments -NoDaemon:$NoDaemon -DisableHooks:$DisableHooks
}

function Write-ExpectedDomain([string] $ProfileHome, [string] $Domain) {
    $path = Join-Path $ProfileHome '.codex-switch-expected-domain'
    $temporary = "$path.codex-switch.$([Guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::WriteAllText($temporary, $Domain + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))
        Set-SecureFileAcl $temporary
        Move-FileAtomically $temporary $path
    }
    finally { if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) } }
}

function Invoke-StagedLogin([string] $Profile, [string[]] $LoginArguments, [string] $ExpectedDomain) {
    $stageRoot = Join-Path $(if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { [IO.Path]::GetTempPath() }) 'codex-switch\login-staging'
    $stageHome = Join-Path $stageRoot ([Guid]::NewGuid().ToString('N'))
    $published = $false
    $discardStage = $false
    try {
        [void] [IO.Directory]::CreateDirectory($stageHome)
        $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        & icacls.exe $stageHome '/inheritance:r' '/grant:r' ('*' + $sid + ':(OI)(CI)F') > $null
        if ($LASTEXITCODE -ne 0) { throw 'could not secure temporary login home' }
        $config = Join-Path $script:ActiveHome 'config.toml'
        if ([IO.File]::Exists($config)) { Copy-FileAtomically $config (Join-Path $stageHome 'config.toml') }
        Invoke-CodexAtHome $stageHome (@('login') + $LoginArguments)
        if ($script:LastCodexExitCode -ne 0) {
            $stillActive = if ($script:ActiveProfile) { " The active account is still $($script:ActiveProfile)." } else { '' }
            throw "sign-in did not finish, so nothing changed.$stillActive"
        }
        $stageAuth = Join-Path $stageHome 'auth.json'
        Assert-Auth $stageAuth $Profile
        $metadata = Get-AuthMetadata $stageAuth
        if ($ExpectedDomain -and $metadata.Domain -cne $ExpectedDomain) {
            $discardStage = $true
            throw "login used a different account domain; expected $ExpectedDomain"
        }
        $profileHome = Prepare-Profile $Profile
        $profileAuth = Join-Path $profileHome 'auth.json'
        $domainPath = Join-Path $profileHome '.codex-switch-expected-domain'
        $authBefore = if ([IO.File]::Exists($profileAuth)) { [IO.File]::ReadAllBytes($profileAuth) } else { $null }
        $domainBefore = if ([IO.File]::Exists($domainPath)) { [IO.File]::ReadAllBytes($domainPath) } else { $null }
        $markerBefore = if ([IO.File]::Exists($script:ActiveMarker)) { [IO.File]::ReadAllBytes($script:ActiveMarker) } else { $null }
        $authPublished = $false; $domainPublished = $false; $markerPublished = $false
        try {
            Copy-FileAtomically $stageAuth $profileAuth
            $authPublished = $true
            if ($ExpectedDomain) { Write-ExpectedDomain $profileHome $ExpectedDomain; $domainPublished = $true }
            if ($env:CODEX_SWITCH_KEEP_ACTIVE -ne '1' -or -not $script:ActiveProfile) {
                Write-ActiveMarker $Profile
                $markerPublished = $true
            }
        }
        catch {
            $publicationError = $_
            try {
                if ($markerPublished) { Restore-FileAtomically $script:ActiveMarker $markerBefore }
                if ($domainPublished) { Restore-FileAtomically $domainPath $domainBefore }
                if ($authPublished) { Restore-FileAtomically $profileAuth $authBefore }
            }
            catch { throw "login publication failed and rollback failed: $($_.Exception.Message); secured staged login: $stageHome" }
            throw $publicationError
        }
        $published = $true
        if ($markerPublished) { [Console]::Out.WriteLine('Signed in and selected Codex profile: {0}', $Profile) }
        else { [Console]::Out.WriteLine('Signed in to Codex profile: {0}', $Profile) }
    }
    finally {
        $root = [IO.Path]::GetFullPath($stageRoot).TrimEnd([char[]] @('\','/')) + [IO.Path]::DirectorySeparatorChar
        $resolvedHome = [IO.Path]::GetFullPath($stageHome)
        if ($resolvedHome.StartsWith($root, [StringComparison]::OrdinalIgnoreCase) -and [IO.Directory]::Exists($resolvedHome)) {
            if ($published -or $discardStage -or -not [IO.File]::Exists((Join-Path $resolvedHome 'auth.json'))) {
                Remove-Item -LiteralPath $resolvedHome -Recurse -Force
            }
            else {
                [Console]::Error.WriteLine('codex-switch: uninstalled login remains in secured staging home: {0}', $resolvedHome)
            }
        }
    }
}

try {
    $arguments = $CommandArguments
    if ($arguments.Count -eq 1 -and @('-h','--help','help') -contains $arguments[0]) { Write-Usage; exit 0 }
    if ($arguments.Count -eq 0) {
        if (-not (Test-Interactive)) { Stop-WithError 'a command or profile is required' 64 }
        if (-not (Get-Python)) { Stop-WithError 'the menu needs Python 3.9 or later; without it, run: codex-switch <profile>' 64 }
    }
    $homeInput = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
    if (-not [IO.Path]::IsPathRooted($homeInput)) { Stop-WithError 'CODEX_HOME or USERPROFILE must resolve to an absolute path' }
    $script:ActiveHome = [IO.Path]::GetFullPath($homeInput).TrimEnd([char[]] @('\','/'))
    [void] [IO.Directory]::CreateDirectory($script:ActiveHome)
    $script:ActiveMarker = Join-Path $script:ActiveHome '.codex-switch-active'
    $script:ActiveProfile = $null
    if ([IO.File]::Exists($script:ActiveMarker)) {
        $candidate = Read-FirstLine $script:ActiveMarker
        if (Test-ValidProfileName $candidate) { $script:ActiveProfile = $candidate }
        elseif ($candidate -and $candidate.EndsWith('.')) {
            $canonical = $candidate.TrimEnd([char] '.')
            if ((Test-ValidProfileName $canonical) -and [IO.Directory]::Exists("$($script:ActiveHome)-$canonical")) {
                $script:ActiveProfile = $canonical
            }
        }
    }

    $command = if ($arguments.Count) { $arguments[0].ToLowerInvariant() } else { '__menu' }
    if ($command -eq 'switch' -and $arguments.Count -ge 2 -and @('next','auto') -contains $arguments[1].ToLowerInvariant()) {
        $command = 'next'
    }
    if ($arguments.Count -eq 1 -and @('switch','auth','login') -contains $command) { Invoke-Fix 'no-name' '-' $arguments }
    if (@('add','logout','remove','switch') -contains $command) {
        if ($arguments.Count -ne 2) { Stop-WithError "$command requires exactly one profile$(if ($command -ne 'add') { Get-AccountList })" 64 }
        $profile = $arguments[1]; Assert-ProfileName $profile
    } elseif (@('auth','login') -contains $command) {
        if ($arguments.Count -lt 2) { Stop-WithError "$command requires a profile$(Get-AccountList)" 64 }
        $profile = $arguments[1]; Assert-ProfileName $profile
    } elseif (@('current','list','shell-init') -contains $command) {
        if ($arguments.Count -ne 1) { Stop-WithError "$command does not accept arguments" 64 }
    } elseif (@('dashboard','home','next','auto','run','resume','continue','__menu','__complete') -contains $command) {
    } elseif ($command -eq 'status') {
        if ($arguments.Count -gt 2) { Stop-WithError 'status accepts at most one profile' 64 }
    } else {
        $profile = $arguments[0]
        if ($arguments.Count -ne 1) {
            if ((Test-ValidProfileName $profile) -and [IO.Directory]::Exists("$($script:ActiveHome)-$profile")) {
                Stop-WithError "to pass arguments to Codex as $profile, use: codex-switch run $profile ..." 64
            }
            Invoke-Fix 'command' $profile $arguments
            Stop-WithError "unknown command: $profile.$(Get-Suggestion @($profile, 'commands', 'only'))" 64
        }
        if (-not (Test-ValidProfileName $profile)) {
            Invoke-Fix 'unknown' $profile $arguments
            Stop-WithError "invalid profile name: $profile.$(Get-Suggestion @($profile, 'commands'))" 64
        }
        $command = 'switch'
    }

    if (@('add','auth','continue','login','logout','__menu','remove','resume','run','status','switch') -contains $command) { Migrate-LegacyAuth }
    switch ($command) {
        '__menu' { Invoke-MenuHelper @('menu'); exit $script:HelperExitCode }
        'continue' {
            [void] (Get-Python 'finding conversations and comparing quota')
            Invoke-MenuHelper (@('continue') + @($arguments | Select-Object -Skip 1))
            exit $script:HelperExitCode
        }
        '__complete' { Write-Completions @($arguments | Select-Object -Skip 1); break }
        'current' { if (-not $script:ActiveProfile) { Stop-WithError 'no active profile; select one with: codex-switch <profile>' }; $script:ActiveProfile; break }
        'shell-init' {
            $launcher = (Join-Path $PSScriptRoot 'codex-switch.ps1').Replace("'", "''")
            "function global:codex { & '$launcher' run '--' @args }"
            break
        }
        'list' {
            foreach ($directory in Get-ProfileDirectories) {
                $name = $directory.Name.Substring((Split-Path -Leaf $script:ActiveHome).Length + 1)
                $suffix = if (-not (Test-UsableAuth (Join-Path $directory.FullName 'auth.json'))) { "`t(signed out)" } else { '' }
                if ($script:ActiveProfile -and $name -ieq $script:ActiveProfile) { $suffix += "`t(active)" }
                "$name$suffix"
            }; break
        }
        'add' {
            $profileHome = "$($script:ActiveHome)-$profile"
            if (Test-Path -LiteralPath $profileHome) { Stop-WithError "profile already exists: $profile" }
            [void] (Prepare-Profile $profile); Write-ActiveMarker $profile
            "Added and selected Codex profile: $profile"; "Sign in with: codex-switch login $profile"; break
        }
        { $_ -in @('auth','login') } {
            $profileHome = "$($script:ActiveHome)-$profile"
            $loginArguments = @(if ($arguments.Count -gt 2) { $arguments | Select-Object -Skip 2 })
            if ($loginArguments | Where-Object { $_ -in @('-h','--help','help','status') }) {
                # These only print something, so no profile is created or selected.
                Invoke-CodexAtHome $(if ([IO.Directory]::Exists($profileHome)) { $profileHome } else { $script:ActiveHome }) (@('login') + $loginArguments)
                exit $script:LastCodexExitCode
            }
            $expectedDomain = Get-ExpectedDomain $profileHome
            if ($loginArguments.Count -gt 0 -and $loginArguments[0] -eq '--expect-domain') {
                if ($loginArguments.Count -lt 2) { Stop-WithError '--expect-domain requires a domain' 64 }
                $expectedDomain = $loginArguments[1].ToLowerInvariant()
                if ($expectedDomain -notmatch '^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$') { Stop-WithError 'invalid expected domain' 64 }
                $loginArguments = @($loginArguments | Select-Object -Skip 2)
            }
            Invoke-StagedLogin $profile $loginArguments $expectedDomain
            exit 0
        }
        'logout' {
            $profileHome = "$($script:ActiveHome)-$profile"
            Assert-ProfileExists $profileHome $profile $arguments
            Invoke-Codex $profile @('logout')
            exit $script:LastCodexExitCode
        }
        'remove' {
            $profileHome = "$($script:ActiveHome)-$profile"
            Assert-ProfileExists $profileHome $profile $arguments
            if ($script:ActiveProfile -and $profile -ieq $script:ActiveProfile) { Stop-WithError "cannot remove active profile: $profile (select another one first with: codex-switch <profile>)" }
            $auth = Join-Path $profileHome 'auth.json'; if ([IO.File]::Exists($auth)) { [IO.File]::Delete($auth) }
            foreach ($name in @('config.toml','.codex-switch-config-shared-v1','.codex-switch-expected-domain','skills','plugins','packages','sessions','archived_sessions','thread-writer-locks','history.jsonl','session_index.jsonl','transcription-history.jsonl')) {
                $path = Join-Path $profileHome $name; if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
            }
            try { [IO.Directory]::Delete($profileHome, $false) } catch { }
            "Removed Codex profile: $profile"; break
        }
        'switch' {
            $profileHome = "$($script:ActiveHome)-$profile"
            Assert-ProfileExists $profileHome $profile $arguments
            Assert-Auth (Join-Path $profileHome 'auth.json') $profile $arguments
            Assert-ExpectedDomain $profileHome (Join-Path $profileHome 'auth.json')
            [void] (Prepare-Profile $profile); Write-ActiveMarker $profile
            Enable-CodexInCurrentPowerShell
            "Selected Codex profile: $profile"; break
        }
        { $_ -in @('next','auto') } {
            $skip = if ($arguments[0] -ieq 'switch') { 2 } else { 1 }
            Invoke-Dashboard (@('--next') + @($arguments | Select-Object -Skip $skip))
            if ($script:HelperExitCode -eq 0) { Enable-CodexInCurrentPowerShell }
            exit $script:HelperExitCode
        }
        { $_ -in @('dashboard','home') } {
            Invoke-Dashboard @($arguments | Select-Object -Skip 1)
            exit $script:HelperExitCode
        }
        'status' {
            if ($arguments.Count -ge 2 -and ($arguments[1] -in @('--dashboard', '--all', '-d', '--json'))) {
                Invoke-Dashboard @($arguments | Select-Object -Skip 1)
                exit $script:HelperExitCode
            }
            if ($arguments.Count -eq 2) { $profile = $arguments[1] }
            else { Assert-ActiveProfile 1 $arguments; $profile = $script:ActiveProfile }
            Assert-ProfileName $profile
            $profileHome = "$($script:ActiveHome)-$profile"
            Assert-ProfileExists $profileHome $profile $arguments
            Assert-Auth (Join-Path $profileHome 'auth.json') $profile $arguments
            Assert-ExpectedDomain $profileHome (Join-Path $profileHome 'auth.json')
            Invoke-Codex $profile @('login','status')
            exit $script:LastCodexExitCode
        }
        'resume' {
            $rest = @($arguments | Select-Object -Skip 1)
            $id = [Guid]::Empty
            if ($rest.Count -gt 0 -and (Test-ValidProfileName $rest[0]) -and -not [Guid]::TryParse($rest[0], [ref] $id)) {
                $profile = $rest[0]; $rest = @($rest | Select-Object -Skip 1)
                Assert-ProfileExists "$($script:ActiveHome)-$profile" $profile $arguments
            } else { Assert-ActiveProfile 64 $arguments; $profile = $script:ActiveProfile }
            Assert-Auth (Join-Path "$($script:ActiveHome)-$profile" 'auth.json') $profile (@('resume', $profile) + $rest)
            Invoke-SharedResume $profile $rest
            exit $script:LastCodexExitCode
        }
        'run' {
            # An explicit profile is used for this launch only. The active one stays.
            $rest = @($arguments | Select-Object -Skip 1)
            if ($rest.Count -gt 0 -and (Test-ValidProfileName $rest[0]) -and [IO.Directory]::Exists("$($script:ActiveHome)-$($rest[0])")) {
                $profile = $rest[0]; $rest = @($rest | Select-Object -Skip 1)
            } else {
                # One word could be a mistyped profile, a prompt or a Codex command.
                if ($rest.Count -gt 0 -and (Test-ValidProfileName $rest[0])) { Invoke-Fix 'prompt' $rest[0] $arguments }
                Assert-ActiveProfile 64 $arguments
                $profile = $script:ActiveProfile
            }
            if ($rest.Count -gt 0 -and $rest[0] -eq '--') { $rest = @($rest | Select-Object -Skip 1) }
            $profileHome = "$($script:ActiveHome)-$profile"
            Assert-Auth (Join-Path $profileHome 'auth.json') $profile (@('run', $profile) + $rest)
            Assert-ExpectedDomain $profileHome (Join-Path $profileHome 'auth.json')
            if ($rest.Count -gt 0 -and $rest[0] -eq '--with-hooks') {
                $env:CODEX_SWITCH_DISABLE_HOOKS = '0'
                $rest = @($rest | Select-Object -Skip 1)
            }
            if (Test-SharedResumeArguments $rest) {
                Invoke-SharedResume $profile @($rest | Select-Object -Skip 1)
                exit $script:LastCodexExitCode
            }
            Invoke-Codex $profile $rest -NoDaemon -DisableHooks:($env:CODEX_SWITCH_DISABLE_HOOKS -eq '1')
            exit $script:LastCodexExitCode
        }
    }
}
catch { [Console]::Error.WriteLine('codex-switch: {0}', $_.Exception.Message); exit 1 }
