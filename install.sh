#!/bin/sh

set -eu

script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)

usage() {
    cat >&2 <<'EOF'
Usage: ./install.sh [--codex | --claude] [--yes]

Installs codex-switch and claude-switch, then offers to set up PATH, Tab
completion and Claude quota tracking. It asks before it edits your shell
configuration or Claude settings, and never edits them outside a terminal.

  --codex, --claude   install only one of the two commands
  --yes               make the offered edits without asking
EOF
    exit 64
}

codex=1
claude=1
assume_yes=
for argument do
    case $argument in
        --codex) claude= ;;
        --claude) codex= ;;
        --yes) assume_yes=1 ;;
        *) usage ;;
    esac
done
[ -n "$codex$claude" ] || usage

if [ -n "${CODEX_SWITCH_INSTALL_DIR-}" ]; then
    install_dir=$CODEX_SWITCH_INSTALL_DIR
else
    case "${HOME-}" in
        /*) install_dir="${HOME}/.local/bin" ;;
        *)
            printf '%s\n' 'install.sh: HOME must be set to an absolute path' >&2
            exit 1
            ;;
    esac
fi

# Files ------------------------------------------------------------------------

umask 022
mkdir -p "$install_dir"
install_dir=$(CDPATH= cd "$install_dir" && pwd)

install_tmp=
cleanup() {
    [ -z "$install_tmp" ] || rm -f "$install_tmp"
}
trap 'cleanup' EXIT
trap 'exit 130' HUP INT TERM

install_files() {
    for installed_name do
        install_tmp="${install_dir}/.${installed_name}.install.$$"
        install -m 755 "${script_dir}/bin/${installed_name}" "$install_tmp"
        mv -f "$install_tmp" "${install_dir}/${installed_name}"
        install_tmp=
    done
}

# Each command goes last, so that it never runs without its helpers.
install_files switch-ui.py switch-completion.bash switch-completion.zsh switch-completion.fish
commands=
if [ -n "$codex" ]; then
    install_files codex-switch-migrate.py codex-switch-diagnose.py codex-switch-dashboard.py \
        codex-switch-resume.py codex-switch-menu.py codex-switch
    commands=codex-switch
fi
if [ -n "$claude" ]; then
    install_files claude-switch
    commands="${commands:+${commands} and }claude-switch"
fi
trap - EXIT HUP INT TERM  # Nothing is left to clean up, so Ctrl-C can end a question at once.
printf 'Installed %s to %s\n' "$commands" "$install_dir"

python=1
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    python=
    printf 'Python 3.9 or later was not found. The menus, quota checks and claude-switch need it.\n'
fi
for command_name in ${codex:+codex-switch} ${claude:+claude-switch}; do
    found=$(command -v "$command_name" 2>/dev/null || :)
    case $found in
        ''|"${install_dir}/${command_name}") ;;
        *) printf 'Note: another %s comes first on your PATH: %s\n' "$command_name" "$found" ;;
    esac
done

# Setup ------------------------------------------------------------------------

can_ask() {
    [ -t 0 ] && [ -t 1 ]
}

# Ask before an edit. Outside a terminal the answer is no, unless --yes was given.
agree() {
    [ -z "$assume_yes" ] || return 0
    can_ask || return 1
    printf '%s [Y/n] ' "$1"
    IFS= read -r answer || answer=n
    case $answer in ''|[Yy]*) return 0 ;; *) return 1 ;; esac
}

short() {
    case $1 in
        "${HOME-}"/*) printf '~/%s' "${1#"$HOME"/}" ;;
        *) printf '%s' "$1" ;;
    esac
}

# Print shell code for the install directory plus a suffix, relative to $HOME
# where possible so that the line also suits a shared configuration.
installed_path() {
    case $install_dir in
        "${HOME-}"/*) base='$HOME/' rest=${install_dir#"$HOME"/} ;;
        *) base= rest=$install_dir ;;
    esac
    printf '"%s%s%s"' "$base" "$(printf '%s' "$rest" | sed 's/[\\"$`]/\\&/g')" "$1"
}

configured() {
    [ -f "$config" ] && grep -F -e "$1" "$config" >/dev/null 2>&1
}

# Collect a line for the shell configuration unless it is already there.
want() {
    configured "$2" || lines="${lines}${lines:+
}$1"
}

setup_shell() {
    lines=
    completion=$(installed_path "/switch-completion.${shell_name}")
    if [ "$shell_name" = fish ]; then
        path_line="fish_add_path -g $(installed_path '')"
        completion_line="test -r ${completion}; and source ${completion}"
        route_line='codex-switch shell-init fish | source'
    else
        path_line="export PATH=$(installed_path ':$PATH')"
        completion_line="[ ! -r ${completion} ] || . ${completion}"
        route_line='eval "$(codex-switch shell-init)"'
    fi

    case ":${PATH-}:" in
        *":${install_dir}:"*) ;;
        *) want "$path_line" "$path_line" ;;
    esac
    want "$completion_line" "switch-completion.${shell_name}"
    if [ -n "$codex" ] && ! configured 'codex-switch shell-init'; then
        if ! can_ask || agree 'Should plain `codex` use the account you select? Plain `claude` stays as it is.'; then
            want "$route_line" "$route_line"
        fi
    fi
    if [ -z "$lines" ]; then
        printf 'Your shell is already set up in %s.\n' "$(short "$config")"
        return
    fi

    printf '\nTo finish the setup, this goes at the end of %s:\n\n' "$(short "$config")"
    printf '%s\n' "$lines" | sed 's/^/    /'
    printf '\n'
    if agree 'Add it now?' && mkdir -p "$(dirname "$config")" &&
       printf '\n# codex-switch and claude-switch\n%s\n' "$lines" >> "$config"; then
        printf 'Updated %s. Open a new terminal to use it.\n' "$(short "$config")"
    else
        printf 'Left %s unchanged.\n' "$(short "$config")"
    fi
}

shell_name=$(basename "${SHELL-}")
config=
case $shell_name in
    zsh) config=${ZDOTDIR:-${HOME-}}/.zshrc ;;
    bash)
        config=${HOME-}/.bashrc
        if [ "$(uname)" = Darwin ]; then
            # Terminals on macOS start login shells, which read only the first of these.
            config=${HOME-}/.bash_profile
            for candidate in .bash_profile .bash_login .profile; do
                [ ! -f "${HOME-}/${candidate}" ] || { config=${HOME-}/${candidate}; break; }
            done
        fi
        ;;
    fish) config=${XDG_CONFIG_HOME:-${HOME-}/.config}/fish/conf.d/codex-switch.fish ;;
esac
if [ -n "$config" ]; then
    setup_shell
else
    printf 'Add %s to your PATH. For Tab completion, load switch-completion.bash, .zsh or .fish from there.\n' "$install_dir"
fi

if [ -n "$claude" ]; then
    printf '\n'
    if [ -z "$assume_yes" ] && ! can_ask; then
        printf 'To track Claude quota, run: claude-switch usage-config --install\n'
    elif [ -n "$python" ] && { command -v claude >/dev/null 2>&1 || [ -d "${HOME-}/.claude" ]; }; then
        "${install_dir}/claude-switch" usage-config --install ${assume_yes:+--yes} || :
    else
        printf 'To track Claude quota once Claude Code is installed, open claude-switch and pick "Check quota".\n'
    fi
    printf 'Keep plain `claude` native and invoke `claude-switch` explicitly when you want a managed profile:\n'
    printf '  claude-switch run <profile> -- [claude args...]\n'
    printf 'Optional: to wrap `claude` in your shell, add `eval "$(claude-switch shell-init)"` to your shell config.\n'
fi

printf '\nReady. Run %s to open the menu.\n' "${codex:+codex-switch}${codex:+${claude:+ or }}${claude:+claude-switch}"
