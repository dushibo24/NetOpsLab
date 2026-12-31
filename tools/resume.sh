#!/bin/bash
set -eu
umask 077
cd -- "$(dirname -- "$0")/.."
root=$(pwd -P)
sid=$(cat var/sessions/thread_id)
if ! [[ "$sid" =~ ^[a-f0-9-]{36}$ ]];then echo "Unexpected thread ID";exit 1;fi
exec codex resume -C "$root" "$sid"
