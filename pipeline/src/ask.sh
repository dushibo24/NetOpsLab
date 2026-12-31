#!/bin/bash
set -eu
umask 077
unset CODEX_THREAD_ID CODEX_SESSION_ID CODEX_TOOL_CALL_ID CODEX_CI TMUX TMUX_PANE
root=$(dirname "$0")
state="$root/../../var/state"
state=$(realpath -m "$state")
if [[ ${PWD##*/} == novelty ]]; then
    cat "$root/../prompts/novelty_brief" - > effective_prompt
    exec < effective_prompt
fi
case "$PWD" in
    "$state"/scheduler/design/*|"$state"/scheduler/reviews/*)
        /usr/bin/python3 -B "$root/transfer_guidance.py" > effective_prompt
        exec < effective_prompt
        ;;
esac
# An already running dispatcher still passes the former positive deadline.
seconds=$1
if [[ $seconds != 0 && -f model-route.json ]]; then
    seconds=$(/usr/bin/python3 -IB -c '
import json,sys
sys.path.insert(0,sys.argv[1])
import model_policy as policy
route=json.load(open("model-route.json"))
policy.verify(route,route["role"])
print(0 if policy.unrestricted_time(route) else int(sys.argv[2]))
' "$root" "$seconds")
fi
wrapper=()
if [[ $seconds != 0 ]]; then wrapper=(timeout -k 15 "$seconds"); fi
exec nice -n 12 "${wrapper[@]}" codex exec --model "${2:-gpt-6.3-astra}" --effort "${3:-high}" --ephemeral --ignore-user-config --no-subagents --no-read-memories --skip-git-repo-check --sandbox read-only --disable shell_tool --disable unified_exec --disable apps --disable in_app_browser --web-search live --color never --json -o response.txt -
