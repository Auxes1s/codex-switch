# Tab completion for codex-switch and claude-switch in bash.
_switch_complete() {
    local current=${COMP_WORDS[COMP_CWORD]} found line
    # Bash 3.2 on macOS joins these words if IFS has been changed first.
    found=$("${COMP_WORDS[0]}" __complete "${COMP_WORDS[@]:1:COMP_CWORD}" 2>/dev/null)
    local IFS=$'\n'
    COMPREPLY=()
    for line in $found; do
        line=${line%%$'\t'*}
        [[ $line != "$current"* ]] || COMPREPLY[${#COMPREPLY[@]}]=$line
    done
}
complete -o default -F _switch_complete codex-switch claude-switch
