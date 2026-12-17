# One job on a rented machine, step by step

Paths, proxy, stop verb and detach tool come from `profiles/<platform>.md`. Skip what is already done.

## First time on a platform

- Tell the user what they would not guess, from the profile's "Surface to the user" block: what makes life easier
  (one-click SSH key, GPU-stock alerts) and the clocks that cost data or money (auto-release of a stopped machine, a stop
  that keeps billing, low balance).
- SSH alias with keepalive per machine (`references/run-remote/ssh_transport.md`); console name
  `<project>-<purpose>-<date>`.
- Find out which disk survives a stop and which survives a destroy. It differs everywhere: AutoDL keeps everything on a
  stop for 15 days, RunPod wipes the container disk, vast.ai bills a stopped disk forever, Lambda has no stop at all.

## Before renting

- Check that everything the run refuses to start without exists: each checkpoint with its resolved config, the prepared
  data, the split files.
- Bind one run id to a code commit, a config and a data split. Runs that must share the same code restart together when it
  changes, so batch the changes first.
- **Retrain only for errors that are in the weights.** A wrong architecture, loss or training loop needs retraining. A
  mistake in evaluation (where noise enters, decoding, clipping, calibration) is fixed by re-evaluating the same weights.
  A deliberate difference in protocol is stated, not fixed.
- Rehearse the exact launch command on CPU to the end, export included. A rehearsal that stops during warm-up says nothing
  about learning; look at the first real epoch for that.
- `scripts/preflight_audit.py` on one real batch. Fix the scale of the data upstream (divide each sample by its RMS), not
  the `eps`; why: `references/verifying/methodology.md` §6.

## On the machine

- `nvidia-smi`, `df -h`, `df -i`, and the container's own memory limit (`cat /sys/fs/cgroup/memory.max`). Disks run out of
  inodes before bytes when an evaluation writes many small images.
- Disk needed = checkpoint size × checkpoints kept × runs + scratch. The usual hidden hog is a model cache symlinked onto
  the data disk.
- The image is the environment: no `conda create` on a rental, and no `pip install` that downgrades its torch build.
- Behind the Great Firewall set the mirrors now and time the route the real download will use
  (`references/run-remote/china-network.md`).
- Credentials over stdin into a file on this machine's own disk, never the shared one.

## Launch

- `scripts/node_run.sh.template`, detached. Keep commands a local guard cannot resolve (`rm "$VAR"`, globs) inside the node
  script; a permission prompt at night otherwise stops everything.
- Within a minute: the session is alive and the log shows the first step. Within a few minutes: time the steps, work out
  hours and cost, and then hand control back.
- One pilot first when there are many runs. Release the rest when it passes the check you wrote down beforehand, for
  example that epoch 3 validates better than epoch 1.

## While it runs

`references/run-remote/monitoring_patterns.md`. Timestamps come from the clock of the command that writes them.

| What you see | What to do |
|---|---|
| Died at epoch 1, tracker timeout, spot eviction | retry the identical config; it resumes from its checkpoint |
| Disk above 90 %, `iostream error` in `torch.save` | stop new writers, clear regenerable caches and scratch, ask for more space with the figure in GB |
| CUDA OOM, a code error, an all-zero metric | stop and fix the cause; a retry changes nothing |

Never add a safeguard (clipping, another learning rate) to one arm of a comparison so that it finishes.

## Bring it back and stop

A node that powered itself off still has the results where a stop keeps the disks; on AutoDL boot it without a GPU and pull.
Pull finished runs, those with `DONE`, one by one:

```bash
mkdir -p pulled && rsync -aL --partial-dir=.rsync-partial NODE:RUNS/RUN_ID/ pulled/RUN_ID/ &&
    (cd pulled/RUN_ID && shasum -a 256 -c SHA256SUMS)            # written on the node by node_run.sh
```

`-L` brings the file, not the link. `--partial-dir` resumes after a drop and leaves an older good file whole until the new one
is complete; `--inplace` overwrites it as it goes. Run the same line again after a drop or a new evaluation, and keep the `&&`:
after a failed pull the old files would still match their old hashes. Never `--append-verify`: it skips a file that is already here at the same size, so retrained weights and new metrics stay on the
node while the hashes pulled before still match. Large files that go to cloud storage are faster sent from the node itself. As the last line of the
queue, this copies the finished runs and only those, also when an earlier job failed:

```text
upload_results for f in "$RUNS"/*/DONE; do [ -f "$f" ] || continue; rsync -aL "${f%/DONE}" /durable/PROJECT/ || exit 1; done
```

| Action | Meter | What is left |
|---|---|---|
| Stop, where the profile says it keeps the disks | GPU billing ends, disk may still bill | everything; restart later |
| Release, terminate, destroy | ends | only a separate network volume or shared disk |
| Cancel the shared storage | ends | nothing |

Stop as soon as the results are verified, and read the machine's state back: a failed stop keeps billing. Release only
after `SKILL.md` step 9 and the user's yes. Keep shared storage until the paper is submitted; it is cheap.
