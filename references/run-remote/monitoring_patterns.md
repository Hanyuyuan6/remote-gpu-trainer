# Watching a remote job

The job must finish correctly with nobody watching; `scripts/node_run.sh.template` takes care of that. Watching only
shortens the time until someone reacts.

## Why watchers fail silently

1. A foreground command is killed at the host's limit (Claude Code: 10 minutes). Long waits run in the background.
2. A background watcher dies with its session, and its chip can go on saying "Running". After a restart or a compaction,
   look at the node first, then arm one new watcher.
3. A watcher that never exits never notifies. Give every loop an upper bound.
4. An unquoted `|` in a remote `grep` pattern splits the command; the first half waits on stdin forever. Quote the pattern
   and name the file.
5. "I'll check regularly" is false unless something is armed. Between turns the model does not run, and a cloud scheduler
   has no SSH key.

## The waiter

Connect, look, disconnect, sleep. Never one long connection. This one goes with `scripts/node_run.sh.template`: `NODE` is the
SSH alias, `QLOG` the path of `node_run.log` on the node, `RUNS` the folder set there.

```bash
look() {
    ssh -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 "$NODE" \
        "bash -s -- $(printf '%q ' "$QLOG" "$RUNS")" <<'REMOTE'
log=$(ls -t "$2"/*/run.log "$1" 2>/dev/null | head -n 1)
flock -n "$2/.lock" true; held=$?                                    # 1: held by the node script or a job, 0: free
echo $(($(date +%s) - $(stat -c %Y "$log"))) $held $(df --output=pcent "$2" | tail -n 1 | tr -dc 0-9)
grep 'STOP FAILED' "$1" | tail -n 1; tail -n 2 "$1"; echo "$log:"; tail -c 400 "$log" | tr '\r' '\n' | tail -n 2
REMOTE
}
missed=0
for i in $(seq 120); do                                              # 120 x 90 s = 3 h, then it reports anyway
    if ! out=$(look); then
        missed=$((missed + 1))
        [ "$missed" -lt 5 ] || { echo "no answer 5 times: powered off, or the network. Look in the console."; exit 1; }
        sleep 90; continue
    fi
    missed=0; read -r age held disk <<<"$out"
    if [[ $out == *"STOP FAILED"* ]]; then why="STOP FAILED, the machine is still on"
    elif ! [[ "$age $held $disk" =~ ^[0-9]+\ [01]\ [0-9]+$ ]]; then why="cannot read the state of the node"
    elif [ "$held" -eq 0 ] && [[ $out == *"QUEUE END"* ]]; then why="the queue ended"
    elif [ "$held" -eq 0 ]; then why="nothing runs, and no QUEUE END"
    elif [ "$age" -gt 1800 ]; then why="no log line for $age s"
    elif [ "$disk" -gt 90 ]; then why="disk at $disk %"
    elif grep -qwiE 'nan|inf' <<<"$out"; then why="nan or inf in the last lines"
    else sleep 90; continue; fi
    echo "$why"; echo "$out"; exit 0
done
echo "3 h without an event"; echo "$out"
```

A machine that powers itself off usually does so between two looks, so its end arrives as "no answer"; the console tells which.
Add what only your run can tell: a negative loss, a validation metric outside the reference run's range at the same epoch,
the agreed check-in. An unchanged tick says nothing.

## Reading the state

- **A log proves something happened once, not what is true now.** Finished = no process, and the last line says so. Dead =
  no process, and the last line does not. Stalled = a process, but an old last line. "The string occurs somewhere in the
  log" mixes the three.
- **Wait for what the work produces** (`best.pth`, a result file, `DONE`), not for a sentence the training script prints: a
  script can finish its epochs and hang in teardown without ever printing it. Chain stages with `&&`, so a marker means
  success.
- The waiter and the alarm must not rely on the same test, or one wrong assumption silences both.
- Look for crashes in the run's own log. A shared log still contains yesterday's traceback.
- `pgrep -f train` matches the waiter's own command line; write `[t]rain`.
- A refused connection says nothing about the job. Retry slowly; fast retries get the address blocked. A long poll cut off
  by an idle timeout is not a dead run.
- GPU at 0 % while the log advances: it waits for data. Log frozen while checkpoints advance: output is buffered, run
  `python -u`. Load and free memory on a shared host describe everybody's jobs; the count of kills is in
  `/sys/fs/cgroup/memory.events`.
- An empty TensorBoard tile is a wrong log folder far more often than a dead run; never restart a healthy run over it.
- Files are complete when their number and hashes match, not when the folder exists.

One watcher per run. Starting a new run or a new watcher means stopping the old watcher first.

## What went wrong

| In the log | Cause |
|---|---|
| `iostream error`, `unexpected pos` | disk or inodes full during a save |
| `Killed`, exit 137, no traceback | container memory: workers × a large array in RAM |
| `CUDA out of memory` | batch too large, or another process holds the card |
| `KeyError`, `AttributeError` | config and code disagree |
| early stop far below baseline after a gradient spike | often divergence by chance: rerun the same config once |

## Other hosts

The node's own chain works everywhere. Where the agent has no background runner, let the node send a message at the end
(`curl` to a webhook, a hosted tracker's alert) and read the results in the next turn. Scheduled cloud agents can read a
hosted tracker; they cannot reach the machine, and the SSH key must not be given to them.

For the next session leave four things in the project's state file: the first command to run, the log path, where results
land, and what comes next.
