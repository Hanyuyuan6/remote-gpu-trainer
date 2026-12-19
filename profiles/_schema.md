# Platform Profile Schema

Every `profiles/<platform>.md` describes ONE platform with the **same 8 sections in the same order**, so
they are scannable and diffable. (One sanctioned exception: a *family* profile covering several near-clone
platforms — e.g. `china.md`, `generic-ssh.md` — may append `##` per-platform comparison or diff sections
after §8; the 8 core sections stay fixed and in order. Where the ordinary login fails, a `## 0. CONNECT` comes first, as in `autodl.md`: whoever opens the file needs it before anything else.) A profile owns all the *slow-changing,
per-platform* substrate that the run phases delegate to. It does **not** describe a specific job (that is the sweep file in
`references/run-remote/parallel_ablation.md`) and never repeats the universal gotchas (those live in `references/run-remote/gotchas_universal.md` — link,
don't restate).

Design rule borrowed from SkyPilot / dstack / Ray: **hardware is a CONSTRAINT, not a SKU.** A job asks
for `gpu: A100:8`; the profile owns how that maps to this platform's instance types. **Secrets are
referenced by env-var NAME or file path only — never inline a key**.

## Required structure of `profiles/<platform>.md`

Start each profile with a compact frontmatter block (the machine-readable facts), then the 8 prose
sections.

```yaml
---
platform: <name>            # e.g. runpod
kind: ssh-rental            # ssh-rental | bare-ssh | cloud-api | kubernetes | slurm | workstation
meter_stop_verb: terminate  # the action that STOPS billing (stop | terminate | destroy | release | 关机 |
                            # manual); a family profile may say per-platform, an owned box n/a
meter_stop_irreversible: true   # true | false | mixed (family profiles spanning both)
detach_primitive: tmux      # tmux | sbatch | k8s-job | nohup | kaggle-commit
spot_available: true
spot_grace: ~5s             # SIGTERM→SIGKILL window, or n/a
shared_fs: false            # is there a cross-instance shared filesystem?
inode_cap: none             # ~200K | none | host-dependent
free_egress: true           # download/upload to the wire free?
china_mirror_needed: false  # does it sit behind the GFW?
host_driver_cuda_max: "12.x"
local_nvme: true
---
```

### 1. LAUNCH
Entry points (web console / CLI / REST API / SSH), the canonical create command, and the **env
contract** — what IS the Python env (prebuilt base? a Docker image you choose? Lambda Stack?). State the
rule "the image/base IS the env — do not `conda create` on a rental" if it applies.

### 2. STORAGE MODEL
List every storage tier with its path, speed, and size/inode cap. Then a **survival matrix**:

| Tier | Path | Survives STOP? | Survives DESTROY? | Cap |
|---|---|---|---|---|

State region/DC-lock for any shared/network volume. Name the mount checkpoints MUST go to for the
teardown verb in §5.

### 3. NETWORK
Egress/proxy story, China-mirror relevance (link `references/run-remote/china-network.md` if applicable), how
ports/services are exposed (TB/Jupyter), and the **SSH flavor(s)** — note if proxied/basic SSH cannot
`scp`/`rsync` (then direct-TCP is required) and whether ports change on restart.

### 4. SPOT / INTERRUPTION + RESUME 
The interruption model (spot bid? capacity? auto-shutdown clock? auto-release?), the **detection signal +
grace window**, and the resume hook. Link `references/run-remote/spot-resilience.md` for the cadence formula.

### 5. TEARDOWN / BILLING 
Exactly **what stops the meter** (stop vs terminate vs destroy vs 关机), what each preserves, what is
**irreversible**, and the cost trap (e.g. "stop still bills storage 2×"). This is the most error-prone
section — be precise.

### 6. DAEMON TOOL
The detach primitive (`tmux` / `sbatch` / Job manifest / commit), whether it survives an instance restart
(not just an SSH drop), and any native queue/scheduler. Note if `tmux` must be `apt install`-ed or is
absent (use `nohup … </dev/null >log 2>&1 &`).

### 7. TOP GOTCHAS  (4–16, platform-pinned)
Only the *platform-specific* ones, Symptom → Root cause → Fix. Universal gotchas are referenced, not
repeated. Give each a stable local id (e.g. `RP1`, `VAST2`).

### 8. SETTINGS
The values `scripts/node_run.sh.template` reads on this platform, next to `CODE` and `DEADMAN_SECONDS`, which belong to the
job: `RUNS` (a disk that survives the stop you plan to use),
`PY`, `SETUP` (proxy or module hook, `:` for none), `STOP_CMD` (`:` where stopping loses the disk or does not stop the
meter), plus `HF_HOME` on the data disk (with
`HF_TOKEN_PATH=$HOME/.hf/token` where others can read that disk: a login is stored in `HF_HOME`) and where credentials come from. A profile describes the platform, never one job;
jobs go in the queue file (`references/run-remote/parallel_ablation.md`).
