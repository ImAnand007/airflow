#!/bin/sh
# Run a command on the rented training machine:  tools/scripts/pod.sh HOST PORT 'command'
cd "$(dirname "$0")/../.."
H=$1; P=$2; shift 2
exec ssh -i .secrets/runpod_ed25519 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=.secrets/known_hosts -o ConnectTimeout=15 -o LogLevel=ERROR -p "$P" "root@$H" "$@"
