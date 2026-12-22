# ⚡ codex-switch

[![Test](https://github.com/Auxes1s/codex-switch/actions/workflows/test.yml/badge.svg)](https://github.com/Auxes1s/codex-switch/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/Auxes1s/codex-switch)](https://github.com/Auxes1s/codex-switch/releases/latest)
[![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-blue)](https://github.com/Auxes1s/codex-switch)
[![Shell](https://img.shields.io/badge/shell-bash%20%7C%20zsh%20%7C%20fish%20%7C%20pwsh-blueviolet)](https://github.com/Auxes1s/codex-switch)
[![Codex Verified](https://img.shields.io/badge/Codex%20CLI-0.179.0-success)](https://github.com/openai/codex/releases/tag/rust-v0.179.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Switch between ChatGPT accounts in the Codex CLI, resume local conversations across profiles, and compare rate limits in a terminal dashboard. Each profile keeps its own credentials. `claude-switch` does the same for Claude Code.

There is nothing to memorize: run `codex-switch` or `claude-switch` on its own and pick with the arrow keys.

```text
codex-switch
Active account: work

❯ Switch account
  Resume a conversation         this folder's first
  Continue on the best account  after hitting a limit
  Open Codex
  Sign in
  Check quota
  Quit
```

[Terminal transcripts of every flow](docs/terminal-transcripts.md) · [in a Windows console](docs/windows-console-transcripts.md)

---

## 📑 Table of Contents

- [Overview & Key Features](#-overview--key-features)
- [Why Authentication Used to Get Revoked](#-why-authentication-used-to-get-revoked)
- [Architecture & State Sharing](#-architecture--state-sharing)
- [Quick Start](#-quick-start)
- [Claude Code companion](#claude-code-companion)
- [Usage Guide](#-usage-guide)
  - [The Menu](#the-menu)
  - [After Hitting a Limit](#after-hitting-a-limit)
  - [Profile Switching & Execution](#profile-switching--execution)
  - [Resuming Conversations](#resuming-conversations)
  - [Fixes on the Spot](#fixes-on-the-spot)
  - [Transparent Shell Integration](#transparent-shell-integration)
  - [Live Usage & Rate Limits Dashboard](#-live-usage--rate-limits-dashboard)
  - [Smart Quota Rotation (next / auto)](#-smart-quota-rotation-next--auto)
- [Enterprise Safety & Domain Guards](#-enterprise-safety--domain-guards)
- [Post-Failure Auth Diagnostics](#-post-failure-auth-diagnostics)
- [Full Command Reference](#-full-command-reference)
- [Installation](#-installation)
- [Testing](#-testing)
- [License](#-license)

---

## ✨ Overview & Key Features

When juggling multiple ChatGPT accounts (such as a personal subscription, an enterprise company seat, and a client workspace), traditional credential switching tools copy `auth.json` in and out of `~/.codex`. Copying refreshed credentials between locations can leave competing caches with stale tokens and lead to authentication failures.

`codex-switch` provides an isolated credential architecture for multi-account management:

- 🧭 **Arrow-Key Menu**: Run the command on its own to switch, resume, sign in or check quota. After a switch it offers to open Codex.
- ⏭️ **One Command After a Limit (`continue`)**: Moves to the account with the most quota left and reopens the conversation you were just in.
- 🔒 **Zero Token Copying**: Each profile owns its dedicated `CODEX_HOME` (`~/.codex-<profile>/auth.json`). Normal launches let Codex refresh credentials in place without copying them between profiles.
- 🔄 **Unified Sessions & History**: Session transcripts, conversation rollouts, and search indices are seamlessly shared via `~/.codex`, allowing any profile to view and resume sessions created by another.
- 📊 **Real-Time Rate Limits Dashboard**: Inspect 5-hour and weekly window usage percentages, live reset countdowns, and available free reset credits across all accounts in a terminal view with visual progress bars.
- ⚡ **Sub-Second Quota Caching**: Caches rate limit metrics with a 60-second TTL (`~/.codex/.quota-cache.json`) for instant (<50ms) status and dashboard queries without RPC overhead. Use `--refresh` to force fresh checks.
- ⚡ **Smart Quota Rotation (`next` / `auto`)**: Selects the profile with the most remaining quota, or the shortest time until reset when all profiles are rate-limited. An unknown quota is never assumed to be a full one.
- 🤖 **Smart Profile Recommendation**: Automatically identifies which profile currently has the most available quota so you can switch before hitting rate limits.
- 🛡️ **Enterprise Domain Guards (`--expect-domain`)**: Restricts profiles to specific email domains (e.g. `example.com`), preventing accidental logins into personal accounts on corporate profiles.
- 🧼 **Ambient Credential Scrubbing**: Clears overriding environment variables (`OPENAI_API_KEY`, `CODEX_API_KEY`, `CODEX_ACCESS_TOKEN`, workload-identity variables) so launches always honor the selected profile.
- 🩺 **Non-Leaking Self Diagnostics**: Interrogates Codex's app-server RPC upon unexpected launch errors to pinpoint expired or revoked sessions without exposing credentials or tokens in logs.
- 🪟 **First-Class Cross-Platform**: Fully supported on macOS, Linux (POSIX shell), and Windows (PowerShell 5.1, PowerShell 7+, and CMD).

---

## 🔍 Why Authentication Used to Get Revoked

In legacy workflows, switching profiles involved copying `auth.json` into and out of `~/.codex`. ChatGPT login uses automatically refreshed credentials as documented in the [official Codex authentication docs](https://developers.openai.com/codex/auth).

Every copy becomes a competing refresh-token cache:
1. If a background Codex process, IDE extension, or terminal session refreshes a token in `~/.codex`, the refreshed token is stored only in that location.
2. The inactive profile retained a stale copy of the older token.
3. Upon switching back, stale credentials can fail to refresh and require browser re-authentication. Profile isolation reduces this risk; it cannot prevent server-side revocation or expiry.

`codex-switch` solves this fundamentally:
```text
~/.codex-personal/auth.json   <-- Dedicated refresh-token cache
~/.codex-work/auth.json       <-- Dedicated refresh-token cache
~/.codex-gig/auth.json        <-- Dedicated refresh-token cache
```

Codex launches with `CODEX_HOME=~/.codex-<profile>` and `cli_auth_credentials_store="file"`. During normal use, it refreshes credentials in the selected profile's file.

---

## 🏗️ Architecture & State Sharing

Each profile keeps its credentials in its own Codex home. Profiles share configuration, plugins, skills, and local conversations through `~/.codex`.

```mermaid
flowchart TD
    subgraph Shared["Shared Codex Home (~/.codex)"]
        config["config.toml"]
        skills["skills/"]
        plugins["plugins/"]
        packages["packages/"]
        sessions["sessions/ & archived_sessions/"]
        history["history.jsonl & session_index.jsonl"]
        sqlite["CODEX_SQLITE_HOME (state_5.sqlite, etc.)"]
    end

    subgraph ProfilePersonal["Profile: personal (~/.codex-personal)"]
        authP["auth.json (Personal OAuth Tokens)"]
        symP["Symlinks / Junctions to Shared State"]
    end

    subgraph ProfileWork["Profile: work (~/.codex-work)"]
        authW["auth.json (Work OAuth Tokens)"]
        symW["Symlinks / Junctions to Shared State"]
    end

    symP --> Shared
    symW --> Shared
```

Continuing a conversation under another account sends its saved context to that account. Keep workplace conversations within the accounts and workspaces authorized to handle them.

### Shared Resources Breakdown

| Resource | Scope | Purpose |
| :--- | :--- | :--- |
| `auth.json` | **Isolated** per profile | Keeps OAuth tokens separate; prevents competing refresh-token caches. |
| `config.toml` | **Shared** (`~/.codex`) | Synchronizes model configurations, preferences, and flags across profiles. |
| `skills/`, `plugins/`, `packages/` | **Shared** (`~/.codex`) | Installed extensions and custom skills are instantly available everywhere. |
| `sessions/`, `archived_sessions/` | **Shared** (`~/.codex`) | Session transcripts and rollouts can be resumed from any profile. |
| `history.jsonl`, `session_index.jsonl` | **Shared** (`~/.codex`) | Unified prompt and session search index. |
| SQLite Databases (`state_5.sqlite`, etc.) | **Shared** via `CODEX_SQLITE_HOME` | Centralized titles, projects, goals, message board, and task queues. |

### Automatic Database Migration

When shared session state is first enabled, existing profile session files and SQLite databases (`state_5.sqlite`, `thread_history_1.sqlite`, `goals_1.sqlite`, `queue_1.sqlite`, `memories_1.sqlite`, `logs_2.sqlite`, `agent_message_board_1.sqlite`) are merged into `~/.codex`.

- For duplicate primary keys, records with the newer timestamp are preferred.
- Conflicting updates halt migration safely for manual review.
- Pre-migration snapshots and original files are preserved under `~/.codex/.codex-switch-legacy-state/`.
- Requires Python 3 once for migration. The menu, `continue`, `resume` and the quota commands also use Python 3.9 or later; plain switching and launching do not.

---

## 🚀 Quick Start

### 1. Install `codex-switch`

Install the native Codex CLI, then extract the [latest codex-switch release](https://github.com/Auxes1s/codex-switch/releases/latest) and run the installer from the extracted directory.

**macOS / Linux:**
```sh
./install.sh
```
*(Installs `codex-switch` and `claude-switch` to `~/.local/bin`, then offers to set up PATH, Tab completion and Claude quota tracking. It shows each edit and asks before making it.)*

**Windows (PowerShell):**
```powershell
.\install.ps1
```
*(Installs `codex-switch` to `%LOCALAPPDATA%\Programs\codex-switch\bin`, and asks before changing your user `PATH` and PowerShell profile)*

### 2. Sign In

Run `codex-switch`, choose **Sign in**, and give each ChatGPT account a name. Or name them directly:
```sh
codex-switch login personal
codex-switch login work
```

For remote or headless machines, pass the `--device-auth` flag:
```sh
codex-switch login work --device-auth
```

### 3. Switch, Run, and Carry On

```sh
codex-switch             # The menu
codex-switch work        # Select an account directly
codex-switch continue    # Hit a limit? Same conversation, best account
```

## Claude Code companion

`claude-switch` manages isolated Claude Code profiles (Claude subscriptions,
Anthropic Console API billing, or API/third-party profiles) and shared local
conversations on macOS and Linux. It requires Python 3.9 or later and the native
`claude` CLI. `./install.sh` installs it next to `codex-switch`; add `--claude`
to install only the companion.

Plain `claude` stays completely untouched so Claude Code's normal setup routine,
`/login`, and API workflows behave natively. Invoke `claude-switch` explicitly
whenever you want to switch or launch a managed profile:

```sh
claude-switch                        # menu: switch, resume, sign in, check quota
claude-switch continue               # after a limit: best account, same conversation
claude-switch add default --default  # or choose "Use my current Claude login" in the menu
claude-switch login work --email you@example.com
claude-switch login api --console    # Anthropic Console (API usage billing)
claude-switch add byok --api         # preserves ANTHROPIC_API_KEY / Bedrock / Vertex / Foundry env vars
claude-switch default                # or: claude-switch switch default / use default
claude-switch dashboard              # or: claude-switch home
claude-switch next                   # smart quota rotation across subscription profiles
claude-switch run work -- --model opus  # the active account stays selected
```

`claude-switch` mirrors the `codex-switch` workflow for Claude Code:
- `add default --default` registers `~/.claude` and shares its `settings.json`, `skills/`, `commands/`, `agents/`, `CLAUDE.md`, `projects/`, and `history.jsonl` with managed profiles while keeping credentials and `.claude.json` strictly isolated per profile. Pass `--api` on `add` to preserve `ANTHROPIC_API_KEY` and third-party provider environment variables for that profile.
- `login <profile> [--claudeai | --console] [--email <address>] [--expect-domain <domain>]` (or `auth <profile>`) signs in through Claude Code's native login flow. Use `--console` for Anthropic Console API billing, or launch a signed-out profile with `claude-switch run <profile>` to go through Claude Code's interactive setup wizard. If `--email`, `--expect-domain`, or explicit `--claudeai` checks fail, the profile is signed back out. A cancelled login changes nothing: the active account, saved logins and quota samples stay as they were.
- `claude-switch continue [<id>] [--fork] [--cwd <folder>] [--all]` reopens this folder's last conversation on the account with the most quota left and selects that account. It reads the limit from the conversation itself, so it works even if no quota was recorded. API-billed profiles are never chosen for you.
- `claude-switch run [<profile>] [--] [args...]` launches Claude Code under a profile, without changing the active one and without blocking signed-out onboarding, `auth login` / `auth logout`, Console/API auth, or `--bare` mode. Ambient API environment variables stay scrubbed on subscription profiles unless the profile was added with `--api`, `--bare` is passed, or `CLAUDE_SWITCH_ALLOW_API_ENV=1` is set.
- `claude-switch <profile>` (or `switch` / `use`) selects the active profile. Optional shell wrapping (`eval "$(claude-switch shell-init)"`) is available if you want ordinary `claude` commands to route through the active profile, though keeping `claude` unwrapped is recommended.
- `dashboard` / `home` (`--watch`, `--json`, `status --dashboard`) renders the visual quota and readiness dashboard (marking API/Console profiles as `API`); `next` / `auto` rotates across subscription profiles with the highest remaining quota (or earliest reset time). An account whose quota is unknown comes after every account with known quota left.
- `list` shows each profile's active marker, account/auth summary, and configuration directory. `remove` unregisters a non-active profile and preserves local configuration and conversations.
[Claude Code authentication](https://code.claude.com/docs/en/authentication#credential-management)

### Search and resume local conversations

```sh
claude-switch resume                                # this folder's conversations first
claude-switch resume --last                         # the newest one of this folder
claude-switch resume --last --all                   # the newest one of any folder
claude-switch resume second --search "thesis"
claude-switch resume second <session-id> --fork --cwd ~/new/place
claude-switch resume second --last -- --model sonnet
```

Type in the picker to search titles, project directories, profiles, and session
IDs. It lists sessions even when their source profiles are signed out. `--json`
provides scriptable results, newest first. With redirected input or output, the
default action lists matches.

Close the original session before continuing it with the same ID. The selected
subscription receives its conversation context, and Claude appends new turns
to the original transcript. Use `--fork` to work in parallel with a new session
ID; if the conversation is still open in another window, `claude-switch` offers
that. If a project moved, choose its new location when asked, or pass it with
`--cwd <directory>`.
[Claude Code session management](https://code.claude.com/docs/en/sessions)

A conversation that started under another account opens like any other. In our
check, Claude Code 2.1.353 went on with it under the new account without a
question. It has a safeguard of its own for this, so if it does ask which account
to use, choose the current one; in scripts, pass its `--allow-account-switch`
option after `--`.

### Track usage

The installer offers to turn on quota tracking. You can also do it later under
**Check quota** in the menu, or with `claude-switch usage-config --install`. It
asks before it edits each settings file (`--yes` skips the question) and sets
`statusLine` to a command that records usage for the profile that launched each
session, so one shared status line serves all profiles. An existing status line
keeps its input and display, and without one, plain `claude` sessions show
nothing new. To undo it, restore the command after `--chain=`, or delete the
`statusLine` entry if there is none.

`claude-switch usage-config <profile>` prints the same setting without changing
anything. If your display is defined in a project settings file, use
`--chain '<command>'` and install the generated setting at that scope.

`claude-switch dashboard` shows the last recorded five-hour and weekly limits,
including observation age and reset time. Samples come from sessions launched
through `claude-switch`, from limits found by `continue`, and from the usage that
Claude Code itself last saved for the same account. Missing or expired windows
show as unknown. Run `/usage` inside Claude Code to check the current
subscription on demand. [Claude Code status-line data](https://code.claude.com/docs/en/statusline)

The companion stores its registry and snapshots under
`${XDG_CONFIG_HOME:-$HOME/.config}/claude-switch`. Set
`CLAUDE_SWITCH_STATE_DIR` to use a different location or
`CLAUDE_SWITCH_CLAUDE_BIN` to select another installed Claude Code executable.

---

## 💻 Usage Guide

### The Menu

Run `codex-switch` on its own. Move with the arrow keys, choose with Enter and go back with Esc. The account list opens at once and fills in live quota when Codex has reported it. After a switch or a sign-in, it offers to open Codex or resume a conversation.

Menus and questions only appear in a terminal. With redirected input or output, every command behaves as in a script: it never asks, and prints an error with a hint instead. Without cursor control (`TERM=dumb`), menus use numbers. `NO_COLOR` turns off colors.

### After Hitting a Limit

```sh
codex-switch continue
```

This checks the live quota of every account, selects the one with the most left, and reopens the last conversation of the current folder there. If every account is at its limit, it shows when each one resets and lets you decide. Add a conversation ID to continue another one, `--all` to take the newest from any folder, `--fork` to continue in a copy, `--cwd <folder>` to run elsewhere, and `-- <arguments>` for Codex itself, such as `codex-switch continue -- "carry on"`. If the conversation is still open in another window, Codex itself offers to retry or to fork it.

### Profile Switching & Execution

Switch active profiles with a single argument:
```sh
codex-switch personal
codex-switch work
```

Use another profile for one launch. The active profile stays selected:
```sh
codex-switch run personal exec "review pull request #42"
```

Inspect active selection and profile status:
```sh
codex-switch current       # Prints current active profile
codex-switch list          # Lists all profiles with active/signed-out badges
codex-switch status        # Verifies login status of the active profile
codex-switch status work   # Verifies login status of a specific profile
```

### Resuming Conversations

Search and resume saved local conversations from every profile:

```sh
codex-switch resume                         # Picker: this folder's conversations first
codex-switch resume --last                  # The newest one of this folder
codex-switch resume --last --all            # The newest one of any folder
codex-switch resume <id>                    # A specific one, in its own folder
codex-switch resume <id> --fork             # In a copy with a new ID
codex-switch resume <id> --cwd ../elsewhere # In another folder
codex-switch resume work --search "roadmap" # Under another profile, narrowed down
codex-switch resume work --search "roadmap" --list
codex-switch resume work --json             # Read-only, scriptable, newest first
```

The picker includes all project folders and profiles. Type to search titles,
project paths and IDs. Conversations open in their own folder, so Codex does not
have to ask for it. Resuming never changes the active profile. Noninteractive
invocations print the matching list without starting Codex unless `--last` or
an explicit conversation ID is supplied. Native resume options can follow
`--`, for example `codex-switch resume work --search roadmap -- --model <model>`
(in PowerShell, quote it: `'--'`).

With shell integration enabled, `codex resume`, `codex resume --all` and
`codex resume --last` also use this shared picker or this folder's latest one.
Explicit UUIDs continue to use Codex's native resume command:

```sh
codex-switch run personal resume <conversation-uuid>
codex-switch run work resume <conversation-uuid>
```

Codex filters its native resume picker by the conversation's creator account.
[Codex 0.179.0 resume picker source](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/resume_picker.rs)
In the unwrapped native command, `resume --all` removes only the working-directory
filter. The codex-switch picker queries `thread/list` with `currentAccountOnly:
false` and resumes the selected UUID, preserving creator metadata. The picker
inside an already-running Codex session (`/resume`) and desktop/IDE pickers keep
their native behavior. These changes apply to terminal launches through
codex-switch; they do not patch the installed Codex application.

The launcher sets `features.cli_resume_account_check=false` for its own launches
to allow resuming shared local conversations. It preserves creator metadata and
transcript contents. [Codex 0.179.0 account check source](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/app-server/src/request_processors/thread_resume_account.rs)

POSIX launches use
`--no-daemon`, matching Windows profile runs, to keep runtime authentication in
the selected profile's process. These settings apply to local saved history;
cloud conversations and account-specific remote resources retain their service
access requirements.

### Fixes on the Spot

In a terminal, a command that cannot run offers the fix and then carries on:

| Problem | Offer |
| :--- | :--- |
| The account is signed out, or its login has expired | Sign in now, then run the command. The active profile only changes if the command was a switch. |
| A mistyped account or command | The closest name, the other accounts, or a sign-in under the new name. |
| `switch` or `login` without a name | The accounts to choose from. |
| The conversation's project folder is gone, or `--cwd` names a folder that does not exist | A folder with the same name, the current folder, or one that you type (with Tab completion). |
| No account is active | Choose one. |

Cancelling a login leaves everything as it was, including the previous login of that profile. Pressing Esc reports the original error.

### Transparent Shell Integration

For the most fluid workflow, add shell integration so ordinary `codex` commands automatically route through your active profile.

**Zsh (`~/.zshrc`) / Bash (`~/.bashrc`):**
```sh
eval "$(codex-switch shell-init)"
```

**Fish (`~/.config/fish/config.fish`):**
```fish
codex-switch shell-init fish | source
```

**PowerShell (`$PROFILE`):**
```powershell
Invoke-Expression (codex-switch.ps1 shell-init | Out-String)
```

Now use standard `codex` commands directly:
```sh
codex-switch personal
codex                      # Launches Codex under 'personal'

codex-switch work
codex exec "run tests"     # Runs under 'work'
```

> [!NOTE]
> Shell integration only routes commands in your terminal shell. The desktop app and IDE extension continue using their own standard login in `~/.codex`.

---

### 📊 Live Usage & Rate Limits Dashboard

`codex-switch dashboard` (or `codex-switch home`) connects to Codex's app-server RPC to pull live rate limits, usage metrics, reset countdowns, and reset credits across all configured profiles:

```sh
codex-switch dashboard
```

#### Terminal Dashboard Preview:

```text
================================================================================
  ⚡ CODEX-SWITCH DASHBOARD • REMAINING QUOTA & LIMITS STATUS
================================================================================
  Active Profile : work
  Readiness      : 2 ready • 1 low quota • 0 exhausted • 0 signed out
  Recommended    : Switch to client-corp (highest remaining quota)
--------------------------------------------------------------------------------

● work  (ACTIVE)  [READY]
  Account     : dev@acmecorp.com (ChatGPT Team)
  5-Hour Limit: [██████████████]  82% left (18% used) • Resets in 3h 14m (14:32)
  Weekly Limit: [██████████░░░░]  68% left (32% used) • Resets in 4d 18h

○ personal  [READY]
  Account     : me@gmail.com (ChatGPT Plus)
  5-Hour Limit: [██████████████]  95% left (5% used) • Resets in 4h 45m (16:03)
  Weekly Limit: [██████████████]  91% left (9% used) • Resets in 6d 2h
  Credits     : ✨ 1 free rate limit reset(s) available

○ client-corp  [READY]
  Account     : contractor@client.org (ChatGPT Enterprise)
  5-Hour Limit: [██████████████] 100% left (0% used) • Ready now
  Weekly Limit: [██████████████]  98% left (2% used) • Resets in 6d 22h

--------------------------------------------------------------------------------
  Quick Actions :
    Switch profile : codex-switch <profile>
    Live watch     : codex-switch dashboard --watch
================================================================================
```

#### Dashboard Options:

- **Instant Quota Caching (<50ms)**: Rate limit results are cached for 60 seconds (`~/.codex/.quota-cache.json`) to prevent repeated subprocess and network latency on consecutive queries.
- **Force Fresh Query (`--refresh` / `--no-cache`)**:
  ```sh
  codex-switch dashboard --refresh
  ```
- **Live Watch Mode**: Auto-refreshes terminal metrics every 5 seconds (bypassing cache):
  ```sh
  codex-switch dashboard --watch
  ```
- **Inspect Specific Profile**:
  ```sh
  codex-switch dashboard work
  ```
- **JSON Output**: Machine-readable status report for custom status bar integrations (tmux, Waybar, Starship):
  ```sh
  codex-switch dashboard --json
  ```
- **Shortcut from Status**:
  ```sh
  codex-switch status --dashboard
  ```

### Authentication maintenance

Codex automatically refreshes ChatGPT credentials during normal use. To renew
inactive profiles explicitly and verify their account and quota access, run:

```sh
codex-switch dashboard --refresh-auth
codex-switch dashboard --refresh-auth work --json
```

The first command checks all profiles; the second checks only `work`. Both keep
the active profile selected. Renewal uses Codex's documented
`account/read` request with `refreshToken: true`; Codex writes replacement tokens
directly to each profile's existing credential file. The dashboard displays the
access-token expiry and includes expiry/last-refresh timestamps in JSON, without
including tokens. Expiry claims are display hints; live RPC checks establish
whether authentication works.

`--refresh-auth` bypasses the quota cache and exits nonzero if any requested
profile cannot be verified. Concurrent dashboard and diagnostic checks for the
same profile are serialized with a file lock. This lock coordinates
codex-switch helpers; it does not lock other Codex or IDE processes. The option
cannot be combined with `--watch`, which would repeatedly force token renewal.
It does not install a background renewal schedule.

Refresh tokens can still expire or be revoked by OpenAI or workspace policy.
Neither profile isolation nor a successful refresh guarantees permanent access.
If Codex reports revoked credentials, sign in to that profile again with
`codex-switch login <profile>`. See the [official authentication documentation](https://learn.chatgpt.com/docs/auth).

---

### ⚡ Smart Quota Rotation (`next` / `auto`)

When hitting rate limits during coding or when juggling multiple accounts, rotate automatically without manually inspecting the dashboard:

```sh
codex-switch next
# or
codex-switch auto
```

- **Quota-Driven Switching**: Automatically switches to whichever profile currently has the highest remaining quota. The limit that is closest to running out counts, so a full 5-hour window does not hide an empty weekly one.
- **Unknown Is Not Full**: A profile whose quota is unknown is only chosen when no profile with known quota is left, and the output says that it is unknown.
- **Rate Limit Fallback**: If **all** profiles are rate-limited, it automatically selects whichever profile resets earliest (`resets_at`).
- **Idempotent**: Informs you if the active profile is already the best available without performing an unnecessary switch.
- **Scriptable**: Accepts `--json` for prompt integrations (tmux, Starship) and automated retry wrappers:
  ```sh
  codex-switch next --json
  ```

---

## 🛡️ Enterprise Safety & Domain Guards

### Corporate Domain Locking

To prevent accidentally logging into a personal account when configuring a corporate seat, lock the profile to an expected email domain:

```sh
# Windows PowerShell
codex-switch login work --expect-domain mycompany.com
```

On Windows, the domain guard is validated on every `switch`, `run`, and `status`. If the profile's token claims point to a different email domain, the operation stops immediately.

### Staged Logins

`codex login` revokes and deletes the saved login before a new one succeeds. `codex-switch login` therefore signs in inside a temporary private home and moves the new credentials into the profile only after authentication succeeds. If login fails or is cancelled, the existing credentials, the active profile and the list of profiles stay as they were.

On Windows, the staging home is protected with strict NTFS ACLs (inheritance removed, owner full control), and staged credentials are validated against the expected domain before they are published.

### Ambient Variable Scrubbing

When launching Codex, `codex-switch` unsets ambient authentication variables:
- `OPENAI_API_KEY`
- `CODEX_API_KEY`
- `CODEX_ACCESS_TOKEN`
- `OPENAI_IDENTITY_TOKEN_FILE`
- `OPENAI_FEDERATION_RULE_ID`

This guarantees that an API key set in your terminal environment cannot unintentionally override your profile's ChatGPT credentials.

---

## 🩺 Post-Failure Auth Diagnostics

If Codex exits with a failure code, `codex-switch` launches a diagnostic query bounded to approximately 6 seconds plus process cleanup to Codex's app-server RPC:

- **Pinpoints Revocations**: Distinguishes between network errors, configuration issues, and revoked OAuth refresh tokens.
- **Remediation Commands**: Tells you exactly which profile needs re-authentication:
  ```text
  codex-switch: Codex authentication failed for profile 'work'.
  codex-switch: Codex reports: Your session has ended. Please log in again. (refresh_token_invalidated)
  codex-switch: Sign in again: codex-switch login work
  ```
- **Zero Token Leakage**: Emits only recognized authentication reasons and codes. Unrecognized diagnostic/RPC error text is suppressed; native Codex launch output is preserved.
- Does not run on successful launches or exit statuses unrelated to auth.

---

## 📖 Full Command Reference

| Command | Description |
| :--- | :--- |
| `codex-switch` | Opens the menu: switch, resume, continue, sign in, check quota. |
| `codex-switch <profile>` | Selects `<profile>` as the active Codex profile. |
| `codex-switch continue [<id>] [--fork] [--cwd <folder>] [--all] [-- args...]` | After a limit: selects the best profile and reopens this folder's last conversation. |
| `codex-switch switch <profile>` | Explicit alias to select `<profile>`. |
| `codex-switch next` | Automatically switches to the profile with the highest quota (or shortest reset time). |
| `codex-switch auto` | Alias for `next`. |
| `codex-switch run [<profile>] [--] [args...]` | Runs Codex under `<profile>` (or the active profile if omitted). Never changes the active profile. |
| `codex-switch resume [<profile>] [<id>] [--search <text>] [--list \| --json \| --last] [--all] [--fork] [--cwd <folder>] [-- args...]` | Resumes a conversation from any profile under the chosen one. This folder's come first, and `--last` stays in this folder unless `--all` is given. |
| `codex-switch login <profile> [args...]` | Authenticates `<profile>` via browser login flow and selects it. Automatically creates profile if missing. |
| `codex-switch auth <profile> [args...]` | Alias for `login`. |
| `codex-switch logout <profile>` | Signs out `<profile>` by invoking Codex logout. |
| `codex-switch dashboard [flags] [<profile>]` | Displays rate limits, 5h & weekly window usage, and profile recommendations. |
| `codex-switch home [flags] [<profile>]` | Alias for `dashboard`. |
| `codex-switch status [<profile>]` | Verifies login status using `codex login status`. |
| `codex-switch status --dashboard` | Launches the rate limits dashboard from `status`. |
| `codex-switch list` | Lists all configured profiles with status badges (`active`, `signed out`). |
| `codex-switch current` | Prints the active profile name. |
| `codex-switch add <profile>` | Creates a profile directory and shared links without copying credentials. |
| `codex-switch remove <profile>` | Safely deletes managed profile links and credentials (refuses active profile). |
| `codex-switch shell-init [fish]` | Emits shell wrapper code for transparent `codex` execution. |
| `codex-switch --help` | Displays usage summary. |

### Environment Variables

| Variable | Description |
| :--- | :--- |
| `CODEX_SWITCH_INSTALL_DIR` | Custom installation directory for `install.sh` or `install.ps1`. |
| `CODEX_SWITCH_CODEX_BIN` | Custom Codex binary path (defaults to `codex` on `PATH`). |
| `CODEX_SWITCH_PYTHON` | Python 3 executable path used for menus, conversations, quota, migration and diagnostics. |
| `CODEX_SWITCH_DISABLE_HOOKS` | Set to `1` on Windows to suppress console hook windows (`run --with-hooks` overrides). |

---

## 📦 Installation

### Linux / macOS

Run the install script from the repository:
```sh
git clone https://github.com/Auxes1s/codex-switch.git
cd codex-switch
./install.sh
```

This installs both commands to `~/.local/bin`. In a terminal, it then offers to:

1. add `~/.local/bin` to your `PATH` and load Tab completion, in `~/.zshrc`, your bash profile or a fish `conf.d` file;
2. let plain `codex` use the active account (plain `claude` always stays as it is);
3. turn on [Claude quota tracking](#track-usage) in `~/.claude/settings.json`.

It shows the exact lines first, and leaves a file alone if you say no. Run it again at any time to upgrade; what is already set up is not added twice.

```sh
./install.sh --codex      # only codex-switch
./install.sh --claude     # only claude-switch
./install.sh --yes        # make the offered edits without asking
CODEX_SWITCH_INSTALL_DIR=/usr/local/bin ./install.sh
```

Outside a terminal, it installs the files, edits nothing and prints what is left to do.

### Windows

Open PowerShell and run:
```powershell
git clone https://github.com/Auxes1s/codex-switch.git
cd codex-switch
.\install.ps1
```

The installer copies launcher scripts to `%LOCALAPPDATA%\Programs\codex-switch\bin`. In a terminal, it asks before it appends that folder to your user `PATH` and before it adds Tab completion and `codex` routing to your PowerShell profile. Use `-Yes` to accept both, or `-NoPathUpdate` to leave `PATH` alone. Without a terminal, it only updates `PATH`. Restart your terminal after installing. `claude-switch` needs macOS, Linux or WSL.

---

## Compatibility

The real-binary test verifies shared discovery, resume, and history loading for legacy and paginated conversations on Codex CLI **0.179.0**. A second one drives Codex and Claude Code **2.1.353** in a terminal, with synthetic accounts, through `continue`, `resume`, `--fork`, `--cwd`, the menu and logins that do not finish. It uses three synthetic profiles and checks that their credential files and conversation creator metadata stay intact. The dashboard and authentication diagnostics use synthetic app-server responses in the test suite. [Codex CLI 0.179.0 release](https://github.com/openai/codex/releases/tag/rust-v0.179.0)

Dashboard queries wait for initialization and account refresh before reading quota. They clear ambient authentication variables, use bounded timeouts, and exclude incomplete checks from automatic rotation. The dashboard handles multi-bucket limits, nullable window durations, and backend spend controls. It discards cached results when the profile signs out or its credential file becomes unsafe. [Codex authentication](https://learn.chatgpt.com/docs/auth) · [App-server protocol](https://learn.chatgpt.com/docs/app-server)

## Local data and Git

Codex stores credentials in plaintext on disk in file storage mode. On POSIX, the launcher checks file ownership and rejects symlinked profile homes and linked credential files. Dashboard checks enforce private profile and credential permissions. The quota cache uses private temporary files and atomic writes.

Keep profile directories outside the checkout, including any custom `CLAUDE_SWITCH_STATE_DIR` or `--config-dir`. `.gitignore` covers standard CLI homes, credential files and backups, environment files, quota caches, transcripts, and SQLite databases. Review staged files before pushing. Dashboard output can include account emails and local paths.

## 🧪 Testing

Comprehensive test suites cover POSIX shell scripts, PowerShell scripts, SQLite migration safety, and rate limits formatting. The flow and installer suites drive the real commands in a pseudo-terminal, with synthetic accounts and stand-ins for Codex and Claude Code:

### POSIX Test Suite (macOS / Linux):
```sh
./tests/codex-switch.test.sh          # Launcher; also runs the migration, diagnostics, dashboard, resume and menu suites
python3 ./tests/claude-switch.test.py
python3 ./tests/flows.test.py         # Menus, continue, resume, fixes and account rules for both commands
python3 ./tests/install.test.py       # Set SWITCH_TEST_FISH to include fish if it is not on PATH
```

Optional checks against the installed programs (POSIX). They use throwaway homes and synthetic logins, and never reach the network, the Keychain or a browser:

```sh
export CODEX_SWITCH_TEST_CODEX_BIN=/absolute/path/to/codex
export CLAUDE_SWITCH_TEST_CLAUDE_BIN=/absolute/path/to/claude
python3 tests/codex-compatibility.test.py
python3 tests/real-programs.test.py
```

`python3 tests/record-transcripts.py --real` records [docs/terminal-transcripts.md](docs/terminal-transcripts.md) again. Without `--real`, it leaves out the section with the installed programs.

### Windows Test Suite:
```powershell
.\tests\codex-switch.test.ps1
python .\tests\migration.test.py
python .\tests\dashboard.test.py
python .\tests\resume.test.py
python .\tests\menu.test.py
python .\tests\windows-console.test.py   # The menu with real key presses, in a Windows pseudo console
```

---

## 📄 License

This project is open-source software licensed under the [MIT License](LICENSE).
