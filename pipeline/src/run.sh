#!/bin/bash
set -eu
unset CODEX_THREAD_ID CODEX_SESSION_ID CODEX_TOOL_CALL_ID CODEX_CI TMUX TMUX_PANE
umask 077
export LC_ALL=C.UTF-8
exec nice -n 12 timeout -k 40 "$1" codex exec --model gpt-6.3-astra --effort high --ephemeral --no-subagents --no-read-memories --skip-git-repo-check --sandbox read-only -c approval_policy=never --disable shell_tool --disable unified_exec --disable apps --web-search live --color never --json -c 'mcp_servers.lab.default_tools_approval_mode="approve"' -c 'mcp_servers.lab.command="/usr/bin/python3"' -c "mcp_servers.lab.args=[\"-I\",\"$(dirname "$0")/tools.py\",\"$PWD\"]" -c 'mcp_servers.lab.tool_timeout_sec=3980' -c 'mcp_servers.lab.required=true' -o response.txt -
