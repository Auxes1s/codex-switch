# Tab completion for codex-switch in PowerShell. Dot-source this from $PROFILE.
& {
    $launcher = Join-Path $PSScriptRoot 'codex-switch.ps1'
    $complete = {
        param($wordToComplete, $commandAst, $cursorPosition)
        $words = @($commandAst.CommandElements | Select-Object -Skip 1 | ForEach-Object { $_.ToString() })
        if (-not $wordToComplete) { $words += '' }
        & $launcher __complete @words | ForEach-Object {
            $value, $description = $_ -split "`t", 2
            if ($value -like "$wordToComplete*") {
                New-Object Management.Automation.CompletionResult $value, $value, 'ParameterValue', $description
            }
        }
    }.GetNewClosure()
    Register-ArgumentCompleter -Native -CommandName 'codex-switch', 'codex-switch.ps1', 'codex-switch.cmd' -ScriptBlock $complete
}
