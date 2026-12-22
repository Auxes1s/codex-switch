# Transcripts from a Windows console

Recorded on the Windows runner of GitHub Actions on 2026-12-22 by
[`tests/windows-console.test.py`](../tests/windows-console.test.py), which runs `codex-switch.ps1` in a
Windows pseudo console (ConPTY) and types at it, under Windows PowerShell 5.1 and PowerShell 7. The test
prints these sessions at the end of its run; they are copied from that log unchanged.

The first line of a block is the command, and `»` marks what the person does. On Windows, the menu pointer
is `>`. The accounts are synthetic, and a small program stands in for Codex: lines in `[brackets]` show how
it was started, and "Press Enter to finish in the browser" takes the place of a browser login. The
transcripts of every flow on macOS and Linux are in [terminal-transcripts.md](terminal-transcripts.md).

## Switch account, then launch

Windows PowerShell 5.1:

```text
> powershell.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» presses Down, Down, Up, Up and Enter

Switch account

> personal                    personal@example.com · 5h 95% left · weekly 88% left
  work                        work@example.com · at its limit, resets in 2h 9m · active
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected Codex profile: personal
Open Codex as personal?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Open Codex”

[Codex opens as personal in C:\Users\runneradmin\AppData\Local\Temp\switch-console-lcq50rox\home\projects\shop]
```

PowerShell 7:

```text
> pwsh.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» presses Down, Down, Up, Up and Enter

Switch account

> personal                    personal@example.com · 5h 95% left · weekly 88% left
  work                        work@example.com · at its limit, resets in 2h 9m · active
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected Codex profile: personal
Open Codex as personal?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Open Codex”

[Codex opens as personal in C:\Users\runneradmin\AppData\Local\Temp\switch-console-lcq50rox\home\projects\shop]
```

## Sign in to a new account

Windows PowerShell 5.1:

```text
> powershell.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Sign in”

Sign in
Pick a new account, or one to sign in to again.

> Sign in to another account
  personal                    personal@example.com
  work                        work@example.com

↑↓ move · enter choose · esc back

» chooses “Sign in to another account”

Name this Codex account, for example work or personal:

» types studiopo and presses Enter

Name this Codex account, for example work or personal: studiopo
Starting local login server on http://localhost:1455.
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Successfully logged in
Signed in and selected Codex profile: studiopo
Open Codex as studiopo?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

PowerShell 7:

```text
> pwsh.exe
codex-switch
Active account: studiopo

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Sign in”

Sign in
Pick a new account, or one to sign in to again.

> Sign in to another account
  personal                    personal@example.com
  studiopo                    new@example.com
  work                        work@example.com

↑↓ move · enter choose · esc back

» chooses “Sign in to another account”

Name this Codex account, for example work or personal:

» types studiopw and presses Enter

Name this Codex account, for example work or personal: studiopw
Starting local login server on http://localhost:1455.
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Successfully logged in
Signed in and selected Codex profile: studiopw
Open Codex as studiopw?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

## Check quota

Windows PowerShell 5.1:

```text
> powershell.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Check quota”

================================================================================
  ⚡ CODEX-SWITCH DASHBOARD • REMAINING QUOTA & LIMITS STATUS
================================================================================
  Active Profile : work
  Readiness      : 1 ready • 0 low quota • 1 exhausted • 0 signed out
  Recommended    : Switch to personal (88% quota left)
--------------------------------------------------------------------------------

○ personal  [READY]
  Account     : personal@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26672d 23h; Codex can renew during use
  5-Hour Limit : [█████████████░]  95% left (5% used) • Resets in 2h 9m (03:00)
  Weekly Limit : [████████████░░]  88% left (12% used) • Resets in 3d 2h (Dec 25 03:00)

● work (ACTIVE)  [RATE LIMITED]
  Account     : work@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26672d 23h; Codex can renew during use
  5-Hour Limit : [░░░░░░░░░░░░░░]   0% left (100% used) • Resets in 2h 9m (03:00)
  Weekly Limit : [████████░░░░░░]  60% left (40% used) • Resets in 3d 2h (Dec 25 03:00)

--------------------------------------------------------------------------------
  Quick Actions :
    Auto-rotate    : codex-switch next
    Switch profile : codex-switch <profile>
    Live watch     : codex-switch dashboard --watch
================================================================================

What next?

> Switch to personal  recommended
  Back to the menu
  Quit

↑↓ move · enter choose · esc back

» chooses “Switch to personal”

Selected Codex profile: personal
Open Codex as personal?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

PowerShell 7:

```text
> pwsh.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Check quota”

================================================================================
  ⚡ CODEX-SWITCH DASHBOARD • REMAINING QUOTA & LIMITS STATUS
================================================================================
  Active Profile : work
  Readiness      : 1 ready • 0 low quota • 1 exhausted • 0 signed out
  Recommended    : Switch to personal (88% quota left)
--------------------------------------------------------------------------------

○ personal  [READY]
  Account     : personal@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26672d 23h; Codex can renew during use
  5-Hour Limit : [█████████████░]  95% left (5% used) • Resets in 2h 9m (03:00)
  Weekly Limit : [████████████░░]  88% left (12% used) • Resets in 3d 2h (Dec 25 03:00)

● work (ACTIVE)  [RATE LIMITED]
  Account     : work@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26672d 23h; Codex can renew during use
  5-Hour Limit : [░░░░░░░░░░░░░░]   0% left (100% used) • Resets in 2h 9m (03:00)
  Weekly Limit : [████████░░░░░░]  60% left (40% used) • Resets in 3d 2h (Dec 25 03:00)

--------------------------------------------------------------------------------
  Quick Actions :
    Auto-rotate    : codex-switch next
    Switch profile : codex-switch <profile>
    Live watch     : codex-switch dashboard --watch
================================================================================

What next?

> Switch to personal  recommended
  Back to the menu
  Quit

↑↓ move · enter choose · esc back

» chooses “Switch to personal”

Selected Codex profile: personal
Open Codex as personal?

> Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

## Continue after a limit

Windows PowerShell 5.1:

```text
> powershell.exe continue
work is at its limit, resets in 2h 9m.
Selected Codex profile: personal
Continuing "Fix checkout rounding" as personal (88% quota left).
[Codex opens as personal in C:\Users\runneradmin\AppData\Local\Temp\switch-console-cg2g_a5r\home\projects\shop: codex re
sume 01a1d6f2-6db7-76b0-a8dc-0c68fdbea1bf -C C:\Users\runneradmin\AppData\Local\Temp\switch-console-cg2g_a5r\home\projec
ts\shop]
```

PowerShell 7:

```text
> pwsh.exe continue
work is at its limit, resets in 2h 9m.
Selected Codex profile: personal
Continuing "Fix checkout rounding" as personal (88% quota left).
[Codex opens as personal in C:\Users\runneradmin\AppData\Local\Temp\switch-console-cg2g_a5r\home\projects\shop: codex re
sume 01a1d6f2-6db7-76b0-a8dc-0c68fdbea1bf -C C:\Users\runneradmin\AppData\Local\Temp\switch-console-cg2g_a5r\home\projec
ts\shop]
```

## A typo: the closest name

Windows PowerShell 5.1:

```text
> powershell.exe wrok
There is no account or command called wrok.
Did you mean one of these?

> work                                  closest match
  personal
  Sign in to a new account called wrok
  Cancel

↑↓ move · enter choose · esc cancel

» presses Enter

Selected Codex profile: work
```

PowerShell 7:

```text
> pwsh.exe wrok
There is no account or command called wrok.
Did you mean one of these?

> work                                  closest match
  personal
  Sign in to a new account called wrok
  Cancel

↑↓ move · enter choose · esc cancel

» presses Enter

Selected Codex profile: work
```

## Leaving with Esc changes nothing

Windows PowerShell 5.1:

```text
> powershell.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» presses Esc
```

PowerShell 7:

```text
> pwsh.exe
codex-switch
Active account: work

> Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» presses Esc
```
