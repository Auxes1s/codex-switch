# Tab completion for codex-switch and claude-switch in zsh.
(( $+functions[compdef] )) || { autoload -Uz compinit && compinit -i }

_switch_complete() {
    local line
    local -a choices
    for line in "${(@f)$("${words[1]}" __complete "${(@)words[2,CURRENT]}" 2>/dev/null)}"; do
        [[ -z $line ]] || choices+=("${${line%%$'\t'*}//:/\\:}:${line#*$'\t'}")
    done
    if (( $#choices )); then
        _describe 'choice' choices
    else
        _files
    fi
}
compdef _switch_complete codex-switch claude-switch
