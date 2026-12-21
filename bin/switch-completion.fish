# Tab completion for codex-switch and claude-switch in fish.
function __switch_complete
    set -l words (commandline -opc)
    set -l current (commandline -ct)
    set -l command $words[1]
    set -e words[1]
    command $command __complete $words "$current" 2>/dev/null
end

for name in codex-switch claude-switch
    complete -c $name -f -a '(__switch_complete)'
    complete -c $name -l cwd -r -F
end
