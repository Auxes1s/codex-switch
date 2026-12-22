# Terminal transcripts

Every flow of `codex-switch` and `claude-switch`, recorded by
[`tests/record-transcripts.py`](../tests/record-transcripts.py). Each block is one session at the prompt of
an interactive shell in a pseudo-terminal, copied from its screen. `»` marks what the person does in a menu
or at a question, and what follows is new on the screen. A menu disappears once a choice is made.

The commands are the ones in this repository. In sections 1 to 6, the accounts, quotas and conversations
are synthetic, and small stand-ins take the place of Codex and Claude Code: lines in `[brackets]` show how
they were started, and "Press Enter to finish in the browser" takes the place of a browser login. The same
flows are checked by [`tests/flows.test.py`](../tests/flows.test.py) and
[`tests/install.test.py`](../tests/install.test.py). For codex-switch in a Windows console, see
[windows-console-transcripts.md](windows-console-transcripts.md).

## 1. The menu

Running either command on its own opens it.

### codex-switch: switch account, then launch

The list opens at once and quota fills in when Codex has reported it.

```text
$ codex-switch
codex-switch
Active account: work

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Switch account”

Switch account

❯ personal                    personal@example.com · checking quota…
  client                      signed out
  work                        work@example.com · checking quota… · active
  Sign in to another account

↑↓ move · enter choose · esc back

» waits a moment

❯ personal                    personal@example.com · 5h 95% left · weekly 88% left
  client                      signed out
  work                        work@example.com · at its limit, resets in 2h 9m · active
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected Codex profile: personal
Open Codex as personal?

❯ Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Open Codex”

[Codex opens as personal in ~/projects/shop]
```

### codex-switch: resume

```text
$ codex-switch
codex-switch
Active account: personal

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Resume a conversation”

Resume a conversation as personal
Search: ▏

  This folder
❯ Fix checkout rounding  3m ago
  Add gift cards         1d ago
  Other folders
  Plan the newsletter    1m ago  ~/projects/notes

↑↓ move · enter choose · type to search · esc back

» presses Enter

[Codex opens as personal in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
```

### codex-switch: sign in to a new account

```text
$ codex-switch
codex-switch
Active account: personal

❯ Switch account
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

❯ Sign in to another account
  client                      signed out
  personal                    personal@example.com
  work                        work@example.com

↑↓ move · enter choose · esc back

» chooses “Sign in to another account”

Name this Codex account, for example work or personal:

» types studio

Name this Codex account, for example work or personal: studio
Starting local login server on http://localhost:1455.
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Successfully logged in
Signed in and selected Codex profile: studio
Open Codex as studio?

❯ Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

### codex-switch: check quota

```text
$ codex-switch
codex-switch
Active account: work

❯ Switch account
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
  Readiness      : 1 ready • 0 low quota • 1 exhausted • 1 signed out
  Recommended    : Switch to personal (88% quota left)
--------------------------------------------------------------------------------

○ client  [SIGNED OUT]
  Account     : Unknown Account (Plan unknown)

○ personal  [READY]
  Account     : personal@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26673d 3h; Codex can renew during use
  5-Hour Limit : [█████████████░]  95% left (5% used) • Resets in 2h 9m (06:30)
  Weekly Limit : [████████████░░]  88% left (12% used) • Resets in 3d 2h (Dec 25 06:30)

● work (ACTIVE)  [RATE LIMITED]
  Account     : work@example.com (ChatGPT Plus)
  Auth        : Access token expires in 26673d 3h; Codex can renew during use
  5-Hour Limit : [░░░░░░░░░░░░░░]   0% left (100% used) • Resets in 2h 9m (06:30)
  Weekly Limit : [████████░░░░░░]  60% left (40% used) • Resets in 3d 2h (Dec 25 06:30)

--------------------------------------------------------------------------------
  Quick Actions :
    Auto-rotate    : codex-switch next
    Switch profile : codex-switch <profile>
    Live watch     : codex-switch dashboard --watch
================================================================================

What next?

❯ Switch to personal  recommended
  Back to the menu
  Quit

↑↓ move · enter choose · esc back

» chooses “Switch to personal”

Selected Codex profile: personal
Open Codex as personal?

❯ Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

### claude-switch: switch account, then launch

```text
$ claude-switch
claude-switch
Active account: work

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Claude Code
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Switch account”

Switch account

❯ personal                     personal@example.com · 5h 95% left · weekly 88% left
  client                       signed out
  work                         work@example.com · quota unknown · active
  Use my current Claude login  the one plain claude uses
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected personal.
Open Claude Code as personal?

❯ Open Claude Code
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Open Claude Code”

[Claude Code opens as personal in ~/projects/shop]
```

### claude-switch: resume, narrowing the list by typing

```text
$ claude-switch
claude-switch
Active account: personal

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Claude Code
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Resume a conversation”

Resume a conversation as personal
Search: ▏

  This folder
❯ Fix checkout rounding  3m ago
  Add gift cards         1d ago
  Other folders
  Plan the newsletter    1m ago  ~/projects/notes

↑↓ move · enter choose · type to search · esc back

» types news

Search: news▏

  Other folders
❯ Plan the newsletter  1m ago  ~/projects/notes

↑↓ move · enter choose · type to search · esc back

» presses Enter

[Claude Code opens as personal in ~/projects/notes: claude --resume ~/.config/claude-switch/profiles/personal/projects/notes/36cc811a-72cd-5c07-80ac-a643dace1393.jsonl]
```

### claude-switch: sign in to a signed-out account

```text
$ claude-switch
claude-switch
Active account: personal

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Claude Code
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Sign in”

Sign in
Pick a new account, or one to sign in to again.

❯ Use my current Claude login  the one plain claude uses
  Sign in to another account
  client                       signed out
  personal                     personal@example.com
  work                         work@example.com

↑↓ move · enter choose · esc back

» chooses “client”

Opening browser to sign in…
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Login successful.
Signed in and selected client: client@example.com  max
Open Claude Code as client?

❯ Open Claude Code
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

### claude-switch: check quota

```text
$ claude-switch
claude-switch
Active account: client

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Claude Code
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Check quota”

================================================================================
  ⚡ CLAUDE-SWITCH DASHBOARD • REMAINING QUOTA & LIMITS STATUS
================================================================================
  Active Profile : client
  Readiness      : 3 ready • 0 low quota • 0 exhausted • 0 signed out
  Recommended    : Switch to personal (88% weekly quota left)
--------------------------------------------------------------------------------

● client (ACTIVE)  [READY]
  Account      : client@example.com (Claude Max)
  5-Hour Limit : unknown until Claude Code next reports it
  Weekly Limit : unknown until Claude Code next reports it

○ personal  [READY]
  Account      : personal@example.com (Claude Max)
  5-Hour Limit : [█████████████░]  95% left (5% used) • Resets in 2h 9m (06:30) • sampled 1m ago
  Weekly Limit : [████████████░░]  88% left (12% used) • Resets in 2d 23h (Dec 25 04:20) • sampled 1m ago

○ work  [READY]
  Account      : work@example.com (Claude Max)
  5-Hour Limit : unknown until Claude Code next reports it
  Weekly Limit : unknown until Claude Code next reports it

--------------------------------------------------------------------------------
  Quick Actions :
    Auto-rotate    : claude-switch next
    Switch profile : claude-switch <profile>
    Live watch     : claude-switch dashboard --watch
================================================================================
What next?

❯ Switch to personal      recommended
  Turn on quota tracking  saves limits after each reply
  Back to the menu
  Quit

↑↓ move · enter choose · esc back

» presses Esc
```

### First run

Without accounts, the menu starts with signing in.

```text
$ claude-switch
Welcome to claude-switch
No accounts are set up yet.

❯ Use my current Claude login  the one plain claude uses
  Sign in to an account
  Quit

↑↓ move · enter choose · esc quit

» chooses “Use my current Claude login”

Selected default.
Open Claude Code as default?

❯ Open Claude Code
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

## 2. After hitting a limit

One command moves to the best account and reopens this folder's last conversation.

### codex-switch continue

```text
$ codex-switch current
work
$ codex-switch continue
work is at its limit, resets in 2h 9m.
Selected Codex profile: personal
Continuing "Fix checkout rounding" as personal (88% quota left).
[Codex opens as personal in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
$ codex-switch current
personal
```

### claude-switch continue

The limit is read from the conversation itself, so this works even before any quota was recorded.

```text
$ claude-switch current
work
$ claude-switch continue
work reached its 5-hour limit, which resets in 2h 9m.
Continuing "Fix checkout rounding" as personal (88% weekly quota left).
Resuming work → personal in ~/projects/shop
[Claude Code opens as personal in ~/projects/shop: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
$ claude-switch current
personal
```

### The same from the menu

```text
$ codex-switch
codex-switch
Active account: work

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Continue on the best account”

work is at its limit, resets in 2h 9m.
Selected Codex profile: personal
Continuing "Fix checkout rounding" as personal (88% quota left).
[Codex opens as personal in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
$ codex-switch current
personal
```

```text
$ claude-switch
claude-switch
Active account: work

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Claude Code
  Sign in
  Check quota
  Quit

↑↓ move · enter choose · esc quit

» chooses “Continue on the best account”

work reached its 5-hour limit, which resets in 2h 10m.
Continuing "Fix checkout rounding" as personal (88% weekly quota left).
Resuming work → personal in ~/projects/shop
[Claude Code opens as personal in ~/projects/shop: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
$ claude-switch current
personal
```

### When every account is at its limit

Nothing is chosen silently.

```text
$ codex-switch continue
Where should this conversation continue?
Every account is at its limit; work resets in 2h 10m at 06:30.

❯ personal                    personal@example.com · at its limit, resets in 2h 9m
  client                      signed out
  work                        work@example.com · at its limit, resets in 2h 9m · active
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected Codex profile: personal
Continuing "Fix checkout rounding" as personal.
[Codex opens as personal in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
```

```text
$ claude-switch continue
work reached its 5-hour limit, which resets in 2h 10m.
Where should this conversation continue?
No other account is ready; work resets in 2h 10m at 06:30.

❯ personal                     personal@example.com · at its limit, resets in 2h 10m
  client                       signed out
  work                         work@example.com · at its limit, resets in 2h 10m · active
  Use my current Claude login  the one plain claude uses
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected personal.
Continuing "Fix checkout rounding" as personal.
Resuming work → personal in ~/projects/shop
[Claude Code opens as personal in ~/projects/shop: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
```

## 3. Resume

### This folder comes first, and --last stays in it

The newest conversation is in another folder, so `--last` does not take it unless `--all` is given.

```text
$ codex-switch resume --list
This folder
  1. Fix checkout rounding
     2026-12-22 04:17  ~/projects/shop
     9add30a6-7e74-5b3f-9fec-3d3de91f138a
  2. Add gift cards
     2026-12-21 03:20  ~/projects/shop
     ffdbbdd6-83dc-5e40-bded-462c812b642a
Other folders
  3. Plan the newsletter
     2026-12-22 04:19  ~/projects/notes
     36cc811a-72cd-5c07-80ac-a643dace1393
$ codex-switch resume --last
[Codex opens as work in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
$ codex-switch resume --last --all
[Codex opens as work in ~/projects/notes: codex resume 36cc811a-72cd-5c07-80ac-a643dace1393 -C ~/projects/notes]
```

```text
$ claude-switch resume --list
This folder
  1. Fix checkout rounding  [work]
     2026-12-22 04:17  ~/projects/shop  9add30a6-7e74-5b3f-9fec-3d3de91f138a
  2. Add gift cards  [personal]
     2026-12-21 03:20  ~/projects/shop  ffdbbdd6-83dc-5e40-bded-462c812b642a
Other folders
  3. Plan the newsletter  [personal]
     2026-12-22 04:19  ~/projects/notes  36cc811a-72cd-5c07-80ac-a643dace1393
$ claude-switch resume --last
[Claude Code opens as work in ~/projects/shop: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
$ claude-switch resume --last --all
Resuming personal → work in ~/projects/notes
[Claude Code opens as work in ~/projects/notes: claude --resume ~/.config/claude-switch/profiles/personal/projects/notes/36cc811a-72cd-5c07-80ac-a643dace1393.jsonl]
```

### A conversation ID, --fork and --cwd

Resuming never changes the active account.

```text
$ codex-switch resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a
[Codex opens as work in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
$ codex-switch resume personal 9add30a6-7e74-5b3f-9fec-3d3de91f138a --fork --cwd ../notes
[Codex opens as personal in ~/projects/notes: codex fork 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/notes]
$ codex-switch current
work
```

```text
$ claude-switch resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a
[Claude Code opens as work in ~/projects/shop: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
$ claude-switch resume personal 9add30a6-7e74-5b3f-9fec-3d3de91f138a --fork --cwd ../notes
Resuming work → personal in ~/projects/notes
[Claude Code opens as personal in ~/projects/notes: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl --fork-session]
$ claude-switch current
work
```

## 4. Fixes on the spot

### Signed out: sign in, and go on with the command

```text
$ codex-switch resume client --last
client is signed out. Sign in now? [Y/n]

» presses Enter

client is signed out. Sign in now? [Y/n] yes
Starting local login server on http://localhost:1455.
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Successfully logged in
Signed in to Codex profile: client
[Codex opens as client in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
$ codex-switch current
work
```

```text
$ claude-switch client
client is signed out. Sign in now? [Y/n]

» presses Enter

client is signed out. Sign in now? [Y/n] yes
Opening browser to sign in…
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» finishes signing in

Login successful.
Signed in and selected client: client@example.com  max
$ claude-switch current
client
```

### A typo: the closest name

```text
$ claude-switch wrok
There is no account or command called wrok.
Did you mean one of these?

❯ work                                  closest match
  client
  personal
  Sign in to a new account called wrok
  Cancel

↑↓ move · enter choose · esc cancel

» presses Enter

Selected work.
```

```text
$ codex-switch resme --last
There is no command called resme.
Did you mean one of these?

❯ codex-switch resume  closest match
  codex-switch remove
  Cancel

↑↓ move · enter choose · esc cancel

» presses Enter

[Codex opens as work in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
```

### No name: the accounts to choose from

```text
$ codex-switch switch
Switch account

❯ personal                    personal@example.com · checking quota…
  client                      signed out
  work                        work@example.com · checking quota… · active
  Sign in to another account

↑↓ move · enter choose · esc back

» chooses “personal”

Selected Codex profile: personal
Open Codex as personal?

❯ Open Codex
  Resume a conversation
  Not now

↑↓ move · enter choose · esc quit

» chooses “Not now”
```

### In a script: the same hint as an error, without a question

```text
$ codex-switch wrok < /dev/null
codex-switch: profile does not exist: wrok. Did you mean work?
$ echo "exit status $?"
exit status 1
```

```text
$ claude-switch wrok < /dev/null
claude-switch: unknown profile: wrok. Did you mean work?
$ echo "exit status $?"
exit status 1
```

### A project folder that is gone: choose another

A folder with the same name, known from another conversation, is offered first.

```text
$ codex-switch resume --last --all
This conversation's folder is gone. Where should the conversation continue?
~/old/shop

❯ Use the folder with the same name  ~/projects/shop
  Use this folder                    ~/projects/notes
  Choose another folder
  Cancel

↑↓ move · enter choose · esc back

» presses Enter

[Codex opens as work in ~/projects/shop: codex resume 9add30a6-7e74-5b3f-9fec-3d3de91f138a -C ~/projects/shop]
```

```text
$ claude-switch resume --last --all
This conversation's folder is gone. Where should the conversation continue?
~/old/shop

❯ Use this folder        ~/projects/shop
  Choose another folder
  Cancel

↑↓ move · enter choose · esc back

» chooses “Choose another folder”

Folder:

» types ~/projects/notes

Folder: ~/projects/notes
[Claude Code opens as work in ~/projects/notes: claude --resume ~/.config/claude-switch/profiles/work/projects/shop/9add30a6-7e74-5b3f-9fec-3d3de91f138a.jsonl]
```

### A cancelled login changes nothing

The real `codex login` deletes the saved login before a new one succeeds. codex-switch signs in elsewhere first, so the old login still works.

```text
$ codex-switch login work
Starting local login server on http://localhost:1455.
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» presses Ctrl-C

(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel. ^C
codex-switch: sign-in did not finish, so nothing changed. The active account is still work.
$ echo "exit status $?"
exit status 130
$ codex-switch current
work
$ codex-switch status work
Logged in using ChatGPT
```

```text
$ claude-switch login another
Opening browser to sign in…
(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel.

» presses Ctrl-C

(stand-in) Press Enter to finish in the browser, or Ctrl-C to cancel. ^C
claude-switch: sign-in did not finish, so nothing changed. The active account is still work.
$ echo "exit status $?"
exit status 130
$ claude-switch current
work
$ claude-switch list
client  (signed out)    ~/.config/claude-switch/profiles/client
personal        personal@example.com (max)      ~/.config/claude-switch/profiles/personal
work (active)   work@example.com (max)  ~/.config/claude-switch/profiles/work
```

## 5. Predictable accounts

### run never changes the active account

```text
$ codex-switch run personal exec hello
[Codex opens as personal in ~/projects/shop: codex exec hello]
$ codex-switch current
work
```

```text
$ claude-switch run personal -- --model opus
[Claude Code opens as personal in ~/projects/shop: claude --model opus]
$ claude-switch current
work
```

### next never treats unknown quota as full

No quota is known for `client`. An account with 60% left is still the better choice. Once that one is at its limit too, `client` is used, without any claim about its quota.

```text
$ codex-switch current
work
$ codex-switch next
Switched to Codex profile: personal (60% quota left)
```

```text
$ codex-switch current
work
$ codex-switch next
Switched to Codex profile: client (quota unknown)
```

```text
$ claude-switch current
work
$ claude-switch next
Switched to Claude profile: personal (60% 5h quota left)
```

```text
$ claude-switch current
work
$ claude-switch next
Switched to Claude profile: client (quota unknown)
```

## 6. Installing

One command, which shows every edit and asks before making it.

```text
$ ./install.sh
Installed codex-switch and claude-switch to ~/.local/bin
Should plain `codex` use the account you select? Plain `claude` stays as it is. [Y/n]

» presses Enter

To finish the setup, this goes at the end of ~/.zshrc:

    export PATH="$HOME/.local/bin:$PATH"
    [ ! -r "$HOME/.local/bin/switch-completion.zsh" ] || . "$HOME/.local/bin/switch-completion.zsh"
    eval "$(codex-switch shell-init)"

Add it now? [Y/n]

» presses Enter

Updated ~/.zshrc. Open a new terminal to use it.

Quota tracking for ~/.claude sets statusLine in ~/.claude/settings.json
to a command that saves the limits Claude Code reports. Your current status line stays as it is.
Edit that file? [Y/n]

» presses Enter

Edit that file? [Y/n] yes
Quota tracking is on.
Keep plain `claude` native and invoke `claude-switch` explicitly when you want a managed profile:
  claude-switch run <profile> -- [claude args...]
Optional: to wrap `claude` in your shell, add `eval "$(claude-switch shell-init)"` to your shell config.

Ready. Run codex-switch or claude-switch to open the menu.
$ cat ~/.zshrc
# my settings

# codex-switch and claude-switch
export PATH="$HOME/.local/bin:$PATH"
[ ! -r "$HOME/.local/bin/switch-completion.zsh" ] || . "$HOME/.local/bin/switch-completion.zsh"
eval "$(codex-switch shell-init)"
$ cat ~/.claude/settings.json
{
  "model": "opus",
  "statusLine": {
    "type": "command",
    "command": "~/.local/bin/claude-switch statusline '--chain=~/my-status-line.sh'"
  }
}
```

### A new terminal afterwards

Tab completes commands, options and account names.

```text
$ codex-switch
add        -- create an account without signing in
continue   -- after a limit: move to the best account and reopen the last conversation
current    -- print the active account
dashboard  -- show the quota of every account
list       -- list accounts
login      -- sign in to an account
logout     -- sign out of an account
next       -- select the account with the most quota left
remove     -- delete an account from this computer
resume     -- search and resume local conversations
run        -- run Codex as an account without selecting it
status     -- check an account's login
switch     -- select an account
work       -- account
```

### Saying no leaves both files as they are

```text
$ ./install.sh
Installed codex-switch and claude-switch to ~/.local/bin
Should plain `codex` use the account you select? Plain `claude` stays as it is. [Y/n]

» answers n

Should plain `codex` use the account you select? Plain `claude` stays as it is. [Y/n] n

To finish the setup, this goes at the end of ~/.zshrc:

    export PATH="$HOME/.local/bin:$PATH"
    [ ! -r "$HOME/.local/bin/switch-completion.zsh" ] || . "$HOME/.local/bin/switch-completion.zsh"

Add it now? [Y/n]

» answers n

Add it now? [Y/n] n
Left ~/.zshrc unchanged.

Quota tracking for ~/.claude sets statusLine in ~/.claude/settings.json
to a command that saves the limits Claude Code reports. Your current status line stays as it is.
Edit that file? [Y/n]

» answers n

Edit that file? [Y/n] no
Left unchanged. To turn it on later: claude-switch usage-config --install
Keep plain `claude` native and invoke `claude-switch` explicitly when you want a managed profile:
  claude-switch run <profile> -- [claude args...]
Optional: to wrap `claude` in your shell, add `eval "$(claude-switch shell-init)"` to your shell config.

Ready. Run codex-switch or claude-switch to open the menu.
$ cat ~/.zshrc
# my settings
$ cat ~/.claude/settings.json
{"model": "opus", "statusLine": {"type": "command", "command": "~/my-status-line.sh"}}
```

## 7. With the real programs

The same commands with the installed Codex and Claude Code. Accounts and conversations are still synthetic. A local server plays the ChatGPT backend, and nothing else can reach the network, see [`tests/real.py`](../tests/real.py). [`tests/real-programs.test.py`](../tests/real-programs.test.py) checks these flows.

### Codex 0.179.0: continue after a limit

```text
$ codex-switch current
work
$ codex-switch continue
work is at its limit, resets in 2h 9m.
Selected Codex profile: personal
Continuing "Synthetic shared conversation" as personal (88% quota left).

(the program fills the whole screen)

  >_ OpenAI Codex (v0.179.0)
     ~/shop

› Synthetic shared conversation

› Ask Codex to do anything

  test-model default · ~/shop
  ← for agents · ? for shortcuts                                                                                             ⚠ 1 warning · f2 to view

» presses Ctrl-C twice

To continue this session, run:
  codex resume 298b6fc8-f2cd-4073-b155-0182b486ffa3
$ codex-switch current
personal
```

### Codex 0.179.0: a conversation ID, for once under another account and in another folder

```text
$ codex-switch current
work
$ codex-switch resume personal d9cdba76-43c0-4752-b34d-d3b1e3eb167d --cwd ../notes

(the program fills the whole screen)

  >_ OpenAI Codex (v0.179.0)
     ~/notes

› Synthetic shared conversation

› Ask Codex to do anything

  test-model default · ~/notes
  ← for agents · ? for shortcuts                                                                                             ⚠ 1 warning · f2 to view

» presses Ctrl-C twice

To continue this session, run:
  codex resume d9cdba76-43c0-4752-b34d-d3b1e3eb167d
$ codex-switch current
work
```

### Claude Code 2.1.354: continue after a limit

```text
$ claude-switch current
work
$ claude-switch continue
work reached its 5-hour limit, which resets in 2h 10m.
Continuing "Fix the checkout rounding" as personal (quota unknown).
Resuming work → personal in ~/shop

(the program fills the whole screen)

 ▐▛███▛█   Claude Code v2.1.354
▝▜██████▀  Opus 5.5 · Claude Max
 ▝▝   ▝▝   ~/shop

❯ Fix the checkout rounding

⏺ I rounded every line item to cents before adding them up.

❯ Now add a test for it
  ⎿  You've hit your session limit
     /upgrade to increase your usage limit.

                                                                                                                                  ◐ medium · /effort
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
❯
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
  ⏵⏵ auto mode on (shift+tab to cycle) · ← for agents

» presses Ctrl-C twice

Resume this session with:
claude --resume 0092f471-f486-43b9-8b13-fd535230d781
$ claude-switch current
personal
```

### Claude Code 2.1.354: a conversation ID, for once under another account and in another folder

```text
$ claude-switch current
work
$ claude-switch resume personal d105371f-5540-45b0-86b5-461f3a393984 --cwd ../notes
Resuming work → personal in ~/notes

(the program fills the whole screen)

 ▐▛███▛█   Claude Code v2.1.354
▝▜██████▀  Opus 5.5 · Claude Max
 ▝▝   ▝▝   ~/notes

❯ Fix the checkout rounding

⏺ I rounded every line item to cents before adding them up.

❯ Now add a test for it
  ⎿  You've hit your session limit
     /upgrade to increase your usage limit.

                                                                                                                                  ◐ medium · /effort
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
❯
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
  ⏵⏵ auto mode on (shift+tab to cycle) · ← for agents

» presses Ctrl-C twice

Resume this session with:
claude --resume d105371f-5540-45b0-86b5-461f3a393984
$ claude-switch current
work
```
