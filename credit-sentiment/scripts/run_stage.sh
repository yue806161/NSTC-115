#!/usr/bin/env bash
# Run one pipeline stage inside a detached tmux session, logging to logs/.
#
#   scripts/run_stage.sh clean --limit 1000
#   scripts/run_stage.sh sentiment --write
#   tmux attach -t csent-clean        # watch it; Ctrl-b d to detach
#
# ENV_NAME defaults to NSTC-115-text-project.
set -euo pipefail

stage="${1:?usage: run_stage.sh <clean|topic.corpus|topic.source_lda|sentiment|aggregate> [args...]}"
shift
cd "$(dirname "$0")/.."
mkdir -p logs
env_name="${ENV_NAME:-NSTC-115-text-project}"
session="csent-${stage//./-}"
log="logs/${stage}-$(date +%Y%m%d-%H%M%S).log"

if tmux has-session -t "$session" 2>/dev/null; then
  echo "tmux session $session already exists; attach with: tmux attach -t $session" >&2
  exit 1
fi

printf -v quoted ' %q' "$@"
tmux new-session -d -s "$session" \
  "mamba run -n $env_name --no-capture-output python -m csent.$stage$quoted 2>&1 | tee $log; echo 'exit code:' \${PIPESTATUS[0]} | tee -a $log; exec bash"
echo "started tmux session $session, log: $log"
