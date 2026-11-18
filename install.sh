#!/bin/sh

set -eu

script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)

case "$#:${1-}" in
    0:)
        set -- codex-switch-migrate.py codex-switch-diagnose.py codex-switch-dashboard.py codex-switch-resume.py codex-switch
        ;;
    1:--claude)
        set -- claude-switch
        ;;
    *)
        printf '%s\n' 'Usage: ./install.sh [--claude]' >&2
        exit 64
        ;;
esac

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

umask 022
mkdir -p "$install_dir"

install_tmp=
cleanup() {
    [ -z "$install_tmp" ] || rm -f "$install_tmp"
}
trap 'cleanup' EXIT HUP INT TERM

for installed_name do
    install_tmp="${install_dir}/.${installed_name}.install.$$"
    install -m 755 "${script_dir}/bin/${installed_name}" "$install_tmp"
    mv -f "$install_tmp" "${install_dir}/${installed_name}"
    install_tmp=
done

printf 'Installed %s to %s\n' "$installed_name" "${install_dir}/${installed_name}"
if [ "$installed_name" = codex-switch ]; then
    printf '%s\n' 'For transparent profile routing, add this to your shell config:'
    printf '%s\n' '  eval "$(codex-switch shell-init)"'
fi
