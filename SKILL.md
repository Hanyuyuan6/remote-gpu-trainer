---
name: "remote-gpu-trainer"
description: "AutoDL/vast.ai/RunPod/Lambda/Paperspace和实验室工作站的远程GPU启动、调试、监控、续训、并行、停止、计算与数据加载优化（榨干GPU）及卡住/OOM/NaN/全零指标排查；可验证状态/selection-best checkpoint/拉回结果。释放实例销毁机器及数据盘，不等同关机。长期镜像/恢复→mirror-research-artifacts。"
license: MIT
---

# Remote GPU Trainer

Take one experiment from a command to a number you can defend, for the least paid GPU time: **run, check, bring back,
stop**. The agent drives the whole path; the user decides the goal, the money, and anything that destroys data.

## What the user decides

- **Spending.** Ask once per session, with the goal and the total budget, and write the user's words in the state file.
  Inside that total, choose and start machines without asking again. A larger total, a new goal or a new session gets one
  confirming sentence.
- **Destroying.** Release, terminate, destroy, or deleting anything not provably regenerable: each needs its own yes.
  A shutdown that keeps the disks does not. "Safe to release" is a state to report, not permission to release.
- **Changing the science.** Protocol, data split, metric, seeds, publication.

Everything else goes ahead: probing, diagnosing, fixing, resuming, pulling, retrying a failed job with the same config.
Stop a run for leakage, a wrong checkpoint or config, a leaked secret or overspending; never idle a paid node over
missing paperwork that could not make a number wrong.

Keys live in environment variables or files, travel over stdin, and never appear in a command, a log or a shared disk.
A token on a rented machine is short-lived, scoped, and deleted after use.

## The path

1. **Read `profiles/my-machines.md` if there is one**: the machines the user already has and how to reach them. What fits a free
   one goes there before anything is rented. Then read one profile, `profiles/<platform>.md`: paths, proxy, what stops the meter,
   what a stop destroys. Training and inference run on the node, never on the operator's machine; locally, never in conda `base`
   (`references/run-local/`).
2. **Before renting.** Run the exact launch command on CPU with tiny data through every stage: stage switches, a save and
   reload, validation, test, export. Losses stay finite and the parameter count matches the reference. Run
   `scripts/preflight_audit.py` on one real batch (a normalization layer whose eps outweighs the signal trains on eps).
   Check that every config, checkpoint and dataset the run needs exists.
3. **Launch the node's own chain**, detached: `scripts/node_run.sh.template` arms a dead-man timer (planned runtime × 1.5 +
   the pull window), probes the GPU and disk, runs the queue, hashes the results and powers off. Where a stop loses the
   disk or keeps billing, `STOP_CMD` is `:` (profile §8): then nothing on the node stops the meter, you do, after step 8.
   Start it before any local step that can wait for a person: an unanswered prompt idles a paid GPU overnight.
4. **In the first minutes, make it fast.** Time about 50 steps (`time_steps` in `scripts/preflight_audit.py`) in a
   copy of the script, since timed steps are real updates, and find what limits them. Waiting
   for data more than 20 % of the time, work left on the CPU that the GPU could do (simulation, transforms, metrics), idle
   memory, missing mixed precision or `torch.compile`: fix it before the long run
   (`references/training/throughput-profiling.md`, T1–T8 data, T9–T18 compute), in samples per second, with the same
   change in every arm of a comparison. If projected hours × price still exceed the budget, tell the user the numbers now.
   If the numbers are for a paper, spend the 30 minutes of `references/verifying/preflight-review.md` before the long run.
5. **Use more machines, not fewer.** Independent runs each get their own, in parallel, once one pilot has passed a check
   fixed in advance; one job per GPU.
6. **Watch with one watcher** that wakes the model only for a finish, a failure, a stall or an agreed check-in
   (`references/run-remote/monitoring_patterns.md`). A status line gives the metric, the reference run's value at the same
   epoch, and the age of the data. A live process is not a learning model.
7. **Before the budget runs out**, if validation is still improving in any arm of the comparison, show the user the curve,
   the extra hours and their cost while there is time to answer; if they extend, re-arm the timer.
8. **Bring back**, then stop. On AutoDL the node has powered itself off by then: boot it without a GPU. Time a small
   transfer on each route (node ↔ object storage, node ↔ this machine) and take the faster; what only passes through this
   machine is deleted after it is verified. Check the hashes on arrival, then shut down and read the stop back. Report with the pictures first (reconstructions, masks, failures), then the numbers.
   Long-term copies belong to `mirror-research-artifacts`.
9. **Before the last copy on a machine is destroyed**: another copy matches by SHA-256, its `best.pth` loads, and the
   reported metric has been recomputed once from the saved predictions. Then ask. At the end of a campaign list the
   machines that hold nothing unique any more, with what their disks still cost, and propose releasing them.

Never edit a script that a running process still executes (bash reads it by byte offset): copy it and start the copy.
After a lost connection, a restart or a compaction, look at the process and the files before believing any status.
No connection, a silent log, two identical stack dumps and a file missing from the shared disk each prove nothing: a run
may be waiting for a slow disk, and a result may lie on the node with only its copy failed. Before you kill, rerun or shut
down, see that the process, its CPU and disk counters and its newest checkpoint all stand still, and look on the node itself.
A full disk is a recovery task: stop new writers, clear regenerable caches, then ask for more space; never shrink the
experiment silently. After the same control step has failed twice, find the cause instead of writing a third version.

## Is the number real?

A surprising number is a bug, an effect or noise until shown which. Before reporting one:

- diff the resolved config against the control, read the curve rather than its endpoint, reproduce into a new path;
- give competing methods the same tuning budget; change one thing at a time when claiming a cause;
- look for leakage in the prepared data, not the preparation code; select on validation, touch test once;
- state seeds and metric direction (PSNR, SSIM, mAP up; LPIPS, NMSE down), and recompute the metric from saved predictions.

A matching hash proves the file, a clean load proves the checkpoint, a fresh evaluation proves the metric. Without ground
truth, show predictions and report no accuracy. Method and worked cases: `references/verifying/methodology.md`.

`scripts/reconcile.py` compares the numbers quoted in a paper, slides or README with the evidence file. A results page
for the author keeps three sections, main line (主线), side evidence (旁证, where old-configuration numbers go) and gaps (缺口).

## When something breaks

| Symptom | Open |
|---|---|
| OOM on the GPU, or a bare "Killed" | `references/training/oom-memory.md`; `references/run-remote/gotchas_universal.md` U9–U11 |
| NaN, loss spikes, precision | `references/training/precision-stability.md` |
| Loss flat, all-zero metric, output ignores input | `references/training/convergence-debugging.md`; `references/verifying/representation-collapse.md` |
| Slow, GPU idle | `references/training/throughput-profiling.md`; `references/training/data-pipeline.md` |
| Resume went wrong, spot eviction | `references/training/checkpoint-resume.md`; `references/run-remote/spot-resilience.md` |
| Multi-GPU hang, launch, multi-node | `references/training/distributed-launch.md`; `references/run-remote/multinode.md` |
| Trouble specific to a task (diffusion, detection, LLM, …) | `references/training/by-domain.md` |
| SSH, transfer, credentials, mainland China network | `references/run-remote/ssh_transport.md`; `references/run-remote/china-network.md` |
| Disk, containers, tools, anything else on the box | `references/run-remote/gotchas_universal.md` |
| Passes the smoke, fails for real | `references/verifying/smoke-hidden-failures.md` |

Step by step, including teardown: `references/run-remote/lifecycle_checklist.md`. Folders on the node:
`references/run-remote/artifact-layout.md`. Open only what the current step needs.
