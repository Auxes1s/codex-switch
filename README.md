# ⚡ codex-switch

[![Test](https://github.com/Auxes1s/codex-switch/actions/workflows/test.yml/badge.svg)](https://github.com/Auxes1s/codex-switch/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/Auxes1s/codex-switch)](https://github.com/Auxes1s/codex-switch/releases/latest)
[![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-blue)](https://github.com/Auxes1s/codex-switch)
[![Shell](https://img.shields.io/badge/shell-bash%20%7C%20zsh%20%7C%20fish%20%7C%20pwsh-blueviolet)](https://github.com/Auxes1s/codex-switch)
[![Codex Verified](https://img.shields.io/badge/Codex%20CLI-0.179.0-success)](https://github.com/openai/codex/releases/tag/rust-v0.179.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Switch between ChatGPT accounts in the Codex CLI, resume local conversations across profiles, and compare rate limits in a terminal dashboard. Each profile keeps its own credentials.

---

## 📑 Table of Contents

- [Overview & Key Features](#-overview--key-features)
- [Why Authentication Used to Get Revoked](#-why-authentication-used-to-get-revoked)
- [Architecture & State Sharing](#-architecture--state-sharing)
- [Quick Start](#-quick-start)
- [Claude Code companion](#claude-code-companion)
- [Usage Guide](#-usage-guide)
  - [Profile Switching & Execution](#profile-switching--execution)
  - [Transparent Shell Integration](#transparent-shell-integration)
  - [Live Usage & Rate Limits Dashboard](#live-usage--rate-limits-dashboard)
  - [Smart Quota Rotation (next / auto)](#smart-quota-rotation-next--auto)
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

- 🔒 **Zero Token Copying**: Each profile owns its dedicated `CODEX_HOME` (`~/.codex-<profile>/auth.json`). Normal launches let Codex refresh credentials in place without copying them between profiles.
- 🔄 **Unified Sessions & History**: Session transcripts, conversation rollouts, and search indices are seamlessly shared via `~/.codex`, allowing any profile to view and resume sessions created by another.
- 📊 **Real-Time Rate Limits Dashboard**: Inspect 5-hour and weekly window usage percentages, live reset countdowns, and available free reset credits across all accounts in a terminal view with visual progress bars.
- ⚡ **Sub-Second Quota Caching**: Caches rate limit metrics with a 60-second TTL (`~/.codex/.quota-cache.json`) for instant (<50ms) status and dashboard queries without RPC overhead. Use `--refresh` to force fresh checks.
- ⚡ **Smart Quota Rotation (`next` / `auto`)**: Selects the profile with the most remaining quota, or the shortest time until reset when all profiles are rate-limited.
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
- Requires Python 3 once for migration; normal day-to-day launches do not require Python.

---

## 🚀 Quick Start

### 1. Install `codex-switch`

Install the native Codex CLI, then extract the [latest codex-switch release](https://github.com/Auxes1s/codex-switch/releases/latest) and run the installer from the extracted directory.

**macOS / Linux:**
```sh
./install.sh
```
*(Installs to `~/.local/bin/codex-switch` by default)*

**Windows (PowerShell):**
```powershell
.\install.ps1
```
*(Installs to `%LOCALAPPDATA%\Programs\codex-switch\bin` and updates user `PATH`)*

### 2. Set Up Your Profiles

Authenticate each ChatGPT account once:
```sh
codex-switch login personal
codex-switch login work
codex-switch login client
```

For remote or headless machines, pass the `--device-auth` flag:
```sh
codex-switch login work --device-auth
```

### 3. Switch and Run

```sh
# Select the active profile
codex-switch work

# Run Codex directly through the active profile
codex-switch run -- exec "summarize project architecture"
```

## Claude Code companion

`claude-switch` manages Claude Code subscription logins and local conversations
on macOS and Linux. It requires Python 3.9 or later and the native `claude` CLI.
The POSIX installer can install the companion on its own.

```sh
./install.sh --claude
eval "$(claude-switch shell-init)"   # add to ~/.zshrc or ~/.bashrc so `claude` uses the active profile
claude-switch add default --default
claude-switch login work --email you@example.com
claude-switch default                # or: claude-switch switch default / use default
claude-switch dashboard              # or: claude-switch home
claude-switch next                   # smart quota rotation (or: claude-switch auto)
claude --model opus
```

`claude-switch` mirrors the `codex-switch` workflow for Claude Code:
- `add default --default` registers `~/.claude` and shares its `settings.json`, `skills/`, `commands/`, `agents/`, `CLAUDE.md`, `projects/`, and `history.jsonl` with managed profiles while keeping credentials and `.claude.json` strictly isolated per profile.
- `login <profile> [--email <address>] [--expect-domain <domain>]` (or `auth <profile>`) signs in through the browser. It signs the profile back out if the resulting account fails the configured email or domain check. A successful login selects the profile and reports duplicate accounts.
- `claude-switch <profile>` (or `switch` / `use`) selects a profile. With `eval "$(claude-switch shell-init)"` in your shell config, ordinary `claude` commands use that profile.
- `dashboard` / `home` (`--watch`, `--json`, `status --dashboard`) renders the visual quota and readiness dashboard; `next` / `auto` rotates to the profile with the highest remaining quota (or earliest reset time).
- `list` shows each profile's active marker, account email, subscription tier, and configuration directory. `remove` unregisters a non-active profile and preserves local configuration and conversations.
[Claude Code authentication](https://code.claude.com/docs/en/authentication#credential-management)

### Search and resume local conversations

```sh
claude-switch resume second --search "thesis" --list
claude-switch resume second --search "thesis"
claude-switch resume second --last -- --model sonnet
claude-switch resume second --last --fork
```

The picker searches titles, project directories, profiles, and session IDs.
It lists sessions even when their source profiles are signed out. `--json`
provides scriptable results. With redirected input or output, the default
action lists matches. `--last` selects the newest match.

Close the original session before continuing it with the same ID. The selected
subscription receives its conversation context, and Claude appends new turns
to the original transcript. Use `--fork` to work in parallel with a new session
ID. If a project moved, pass its new location with `--cwd <directory>`.
[Claude Code session management](https://code.claude.com/docs/en/sessions)

### Track usage

Run `claude-switch usage-config <profile>` to generate a `statusLine` setting.
Add that property to the profile's `settings.json` while keeping its other
settings. The generated command records usage for the profile that launched
each session, so one shared status line serves all profiles. It forwards the
original input and display to any existing user status line. If your display
is defined in a project settings file, use `--chain '<command>'` and install
the generated setting at that scope.

`claude-switch dashboard` shows the last recorded five-hour and weekly limits,
including observation age and reset time. Samples come from responses in
sessions launched through `claude-switch run` or `resume`. Missing or expired
windows show as unknown. Run `/usage` inside Claude Code to check the current
subscription on demand. [Claude Code status-line data](https://code.claude.com/docs/en/statusline)

The companion stores its registry and snapshots under
`${XDG_CONFIG_HOME:-$HOME/.config}/claude-switch`. Set
`CLAUDE_SWITCH_STATE_DIR` to use a different location or
`CLAUDE_SWITCH_CLAUDE_BIN` to select another installed Claude Code executable.

---

## 💻 Usage Guide

### Profile Switching & Execution

Switch active profiles with a single argument:
```sh
codex-switch personal
codex-switch work
```

Run commands under a specific profile, also selecting it as active:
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

Search and resume saved local conversations from every profile:

```sh
codex-switch resume                         # Shared picker, using the active profile
codex-switch resume work --search "roadmap"  # Find another profile's conversation
codex-switch resume work --search "roadmap" --list
codex-switch resume work --json             # Read-only, scriptable shared list
codex-switch resume work --last             # Most recently updated shared conversation
```

The picker includes all project folders and profiles. Enter a result number to
resume it, `/text` to search titles and project paths, `n`/`p` to change pages,
or `q` to cancel. Searching, listing and cancelling preserve the active profile;
selecting a conversation runs it under the chosen profile. Noninteractive
invocations print the matching list without starting Codex unless `--last` or
an explicit conversation UUID is supplied. Native resume options can follow
`--`, for example `codex-switch resume work --search roadmap -- --model <model>`.

With shell integration enabled, `codex resume`, `codex resume --all` and
`codex resume --last` also use this shared picker or shared latest selection.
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

### Transparent Shell Integration

For the most fluid workflow, add shell integration so ordinary `codex` commands automatically route through your active profile.

**Zsh (`~/.zshrc`) / Bash (`~/.bashrc`):**
```sh
eval "$(codex-switch shell-init)"
```

**Fish (`~/.config/fish/config.fish`):**
```fish
codex-switch shell-init | source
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

- **Quota-Driven Switching**: Automatically switches to whichever profile currently has the highest remaining quota.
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

### Atomic Staged Logins (Windows)

On Windows, `login` authenticates inside an isolated temporary staging home protected with strict NTFS ACLs (inheritance removed, owner full control). Staged credentials are validated against the expected domain and published atomically to the profile home only after authentication succeeds. If login fails or is cancelled, existing credentials remain untouched.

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
| `codex-switch <profile>` | Selects `<profile>` as the active Codex profile. |
| `codex-switch switch <profile>` | Explicit alias to select `<profile>`. |
| `codex-switch next` | Automatically switches to the profile with the highest quota (or shortest reset time). |
| `codex-switch auto` | Alias for `next`. |
| `codex-switch run [<profile>] [--] [args...]` | Runs Codex under `<profile>` (or active profile if omitted); an explicit profile also selects it as active. |
| `codex-switch resume [<profile>] [--search <text>] [--list \| --json \| --last]` | Searches local conversations across profiles and resumes the selection under the chosen profile. |
| `codex-switch login <profile> [args...]` | Authenticates `<profile>` via browser login flow. Automatically creates profile if missing. |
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
| `codex-switch shell-init` | Emits shell wrapper code for transparent `codex` execution. |
| `codex-switch --help` | Displays usage summary. |

### Environment Variables

| Variable | Description |
| :--- | :--- |
| `CODEX_SWITCH_INSTALL_DIR` | Custom installation directory for `install.sh` or `install.ps1`. |
| `CODEX_SWITCH_CODEX_BIN` | Custom Codex binary path (defaults to `codex` on `PATH`). |
| `CODEX_SWITCH_PYTHON` | Python 3 executable path used for migration, diagnostics, and dashboard. |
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

By default, binaries are placed in `~/.local/bin`. Ensure `~/.local/bin` is in your `PATH`:
```sh
export PATH="$HOME/.local/bin:$PATH"
```

To install to a custom directory (e.g. `/usr/local/bin`):
```sh
CODEX_SWITCH_INSTALL_DIR=/usr/local/bin ./install.sh
```

### Windows

Open PowerShell and run:
```powershell
git clone https://github.com/Auxes1s/codex-switch.git
cd codex-switch
.\install.ps1
```

The installer copies launcher scripts to `%LOCALAPPDATA%\Programs\codex-switch\bin` and automatically appends it to your user `PATH`. Restart your terminal after installing.

---

## Compatibility

The real-binary test verifies shared discovery, resume, and history loading for legacy and paginated conversations on Codex CLI **0.179.0**. It uses three synthetic profiles and checks that their credential files and conversation creator metadata stay intact. The dashboard and authentication diagnostics use synthetic app-server responses in the test suite. [Codex CLI 0.179.0 release](https://github.com/openai/codex/releases/tag/rust-v0.179.0)

Dashboard queries wait for initialization and account refresh before reading quota. They clear ambient authentication variables, use bounded timeouts, and exclude incomplete checks from automatic rotation. The dashboard handles multi-bucket limits, nullable window durations, and backend spend controls. It discards cached results when the profile signs out or its credential file becomes unsafe. [Codex authentication](https://learn.chatgpt.com/docs/auth) · [App-server protocol](https://learn.chatgpt.com/docs/app-server)

## Local data and Git

Codex stores credentials in plaintext on disk in file storage mode. On POSIX, the launcher checks file ownership and rejects symlinked profile homes and linked credential files. Dashboard checks enforce private profile and credential permissions. The quota cache uses private temporary files and atomic writes.

Keep profile directories outside the checkout, including any custom `CLAUDE_SWITCH_STATE_DIR` or `--config-dir`. `.gitignore` covers standard CLI homes, credential files and backups, environment files, quota caches, transcripts, and SQLite databases. Review staged files before pushing. Dashboard output can include account emails and local paths.

## 🧪 Testing

Comprehensive test suites cover POSIX shell scripts, PowerShell scripts, SQLite migration safety, and rate limits formatting:

### POSIX Test Suite (macOS / Linux):
```sh
./tests/codex-switch.test.sh
python3 ./tests/migration.test.py
python3 ./tests/diagnostics.test.py
python3 ./tests/dashboard.test.py
python3 ./tests/resume.test.py
python3 ./tests/claude-switch.test.py
```

Optional compatibility check against an installed Codex binary (POSIX):

```sh
CODEX_SWITCH_TEST_CODEX_BIN=/absolute/path/to/codex python3 tests/codex-compatibility.test.py
```

### Windows Test Suite:
```powershell
.\tests\codex-switch.test.ps1
python .\tests\migration.test.py
python .\tests\dashboard.test.py
python .\tests\resume.test.py
```

---

## 📄 License

This project is open-source software licensed under the [MIT License](LICENSE).
