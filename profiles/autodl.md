---
platform: autodl
kind: ssh-rental
meter_stop_verb: 关机           # stops GPU billing AND keeps / and the data disk
meter_stop_irreversible: false  # only 释放 (release) deletes
detach_primitive: tmux          # often missing on a fresh image: nohup
spot_available: false
spot_grace: n/a
shared_fs: true                 # /root/autodl-fs, one per region
inode_cap: ~200K                # on the shared disk, independent of bytes
free_egress: true
china_mirror_needed: true
host_driver_cuda_max: image-dependent
local_nvme: true                # /root/autodl-tmp
---

# Profile: AutoDL

The one profile built from the author's own runs. Gotchas that hold on any machine are in
`references/run-remote/gotchas_universal.md`.

> **Surface to the user up front.** Handy: one-click "设置SSH免密登录" (registers the key, so the agent connects without a
> password), GPU-stock alerts ("订阅GPU通知"), built-in AutoPanel, JupyterLab and TensorBoard. Dangerous: **a stopped
> machine is released after 15 days and its data disk is deleted** (AD-DANGER, §5); low balance stops it too. Only
> `/root/autodl-fs` survives a release.

## 1. LAUNCH

Console: pick a GPU and region in stock → 创建实例 with a PyTorch image → 设置SSH免密登录 once → copy the SSH line and test
`ssh -p <PORT> root@connect.<region>.seetacloud.com nvidia-smi`. Name the machine `<project>-<purpose>-<yyyymmdd>` at
creation and use the same name in `~/.ssh/config`; the port changes when the machine is re-created. There is no platform
CLI for jobs: SSH does everything, and `scripts/autodl_console.js` drives the console (§7.y).

**The image's base conda is the environment (AD6).** `/root/miniconda3/bin/python`, with no other env. Never
`conda create` or clone base here (16 GB for nothing); a local rule against base does not apply to the rented machine.

## 2. STORAGE MODEL

| Tier | Path | Speed, size | Survives 关机 | Survives 释放 |
|---|---|---|---|---|
| System disk | `/` | medium, ~30 GB | yes | no |
| Data disk | `/root/autodl-tmp` | fast NVMe, per plan | yes | no |
| Shared disk | `/root/autodl-fs` | NFS, slow (~30 s per sync), ~200 GB, **~200K inodes** | yes | **yes** |

- Work in `/root/autodl-tmp/<project>/{cache,active,export,quarantine}` (`references/run-remote/artifact-layout.md`);
  checkpoints go to `active/<run-id>/`, never the system disk.
- The shared disk belongs to one region. The same path in another region is another disk (AD3).
- Its inode cap bites first: `df -h` says 34 % while `cp` fails with "No space left" (AD4). Check `df -i`.
- When the data disk is full and `active/` is small, the Hugging Face cache symlinked onto it is the hog (AD5). Set
  `HF_HOME` explicitly. The disk can be enlarged; ask for that before shrinking the experiment.

## 3. NETWORK

- **`source /etc/network_turbo` before every external call** (wandb, HF, pip, git), in every shell (AD1). A wandb push takes
  0.8 s with it and times out after 120 s without.
- Hugging Face: after `network_turbo`, let the file backend bypass the proxy with `export
  NO_PROXY=localhost,127.0.0.1,.xethub.hf.co,xethub.hf.co` (35 MB/s in the northwest region, 2026-11). If it stalls,
  `HF_HUB_DISABLE_XET=1` (AD2). `HF_ENDPOINT=https://hf-mirror.com` only for public files and only with
  `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`: a token in the environment or a cached login is sent to whatever host that variable
  names. Regions differ, so time one real file first, and wrap downloads in `timeout … && break` loops. Table of mirrors: `references/run-remote/china-network.md`.
- Port 6006 is the one exposed custom port. The TensorBoard tile reads only `/root/tf-logs` (AD7).
- SSH is direct TCP, so rsync works. A fresh image may lack the SFTP subsystem: use `scp -O`.
- A connection error alone says nothing about the run, the machine or the billing: look in the console.

## 4. SPOT / INTERRUPTION + RESUME

On demand only, no eviction. What ends a run is a forgotten machine, a reboot, or a GPU that is sold out when you want to
start again. Resume from the latest checkpoint at every start, as everywhere.

## 5. TEARDOWN / BILLING  *(verified 2026-06)*

| Action | Meter | `/` and data disk | Reversible |
|---|---|---|---|
| 关机 (stop) | GPU billing ends; the data disk still bills a little | kept | yes |
| 无卡模式 (no-GPU boot) | about ¥0.10/h | kept | yes |
| 释放 (release) | ends | **deleted** | **no** |

- 关机 is the safe park here, unlike on most platforms, but only for 15 days (**AD-DANGER**: the console shows "关机 15 天后释放").
  For a longer pause copy the closed runs elsewhere first (`mirror-research-artifacts`).
- When unsure, 关机 and ask. Release only on the user's yes, after `SKILL.md` step 9.
- **Dead-man timer.** A stop keeps everything, so a timer is safe; `scripts/node_run.sh.template` arms one. By hand:
  `nohup /bin/sh -c 'sleep <seconds>; /bin/sh /usr/bin/shutdown -h now' >/root/deadman.log 2>&1 & echo $! >/root/deadman.pid`.
  Kill the PID and re-arm to extend.
- **Container shutdown wrapper.** `/usr/bin/shutdown` may be a short shell script without a shebang: a shell runs it, Python's
  `subprocess` with `shell=False` raises `Exec format error`. Call it as `/bin/sh /usr/bin/shutdown -h now`. The wrapper seen
  in use empties `/root/.local/share/Trash` first; nothing worth keeping belongs there.

## 6. DAEMON TOOL

tmux if present. `apt-get install tmux` fails when the proxy is down; then
`nohup bash node_run.sh queue.txt </dev/null >node_run.log 2>&1 &`. The gateway has been seen killing long-lived `nohup`
processes, so install tmux for anything long, or check liveness at every look. Neither survives a 关机.

## 7. TOP GOTCHAS

**AD1 — wandb shows 0 runs, external calls hang.** Machines start without a proxy. Source `/etc/network_turbo` in every
shell. Recover an empty project with `for d in wandb/run-*; do timeout 120 wandb sync "$d"; done`.

**AD2 — HF download stalls in spite of mirror and proxy.** The Xet backend bypasses the mirror (`HF_HUB_DISABLE_XET=1`);
`no_proxy` lists `modelscope.com` but not `modelscope.cn`, so a domestic source goes through the foreign proxy. Time the
route the real download uses.

**AD3 — another machine does not see the shared disk's files.** Different regions. Write on one, read on the other before
relying on it; bridge regions with scp.

**AD4 — "No space left" while `df -h` looks fine.** ~200K inodes on the shared disk, used up by per-sample images. Bound
what an evaluation renders and keep scratch renders on the data disk.

**AD5 — data disk full, `active/` small.** `du -sh ~/.cache/huggingface/hub/models--* | sort -rh`. Show the user exact
targets and sizes before deleting; offer a larger disk.

**AD6 — a "no training in base" rule blocks remote commands, or `python3` gives exit 127.** The image ships everything in
base and often only `python`. Use `/root/miniconda3/bin/python`.

**AD7 — TensorBoard tile empty although events exist.** It is pinned to `--logdir /root/tf-logs`. Write there or
`ln -sfn <your-tb> /root/tf-logs/<run>`; check with `curl http://127.0.0.1:6007/data/runs`. Restart it to drop stale tags.

**AD8 — memory jumps to 30 GB at the end of epoch 1.** Validation keeps per-sample values (LPIPS over 2,000 images on the
CPU). Cap what it accumulates.

**AD9 — "no kernel image is available" after installing requirements.** A project's torch pin replaced the image's newer
build. Install with the pins filtered out:
`grep -ivE '^[[:space:]]*(torch|torchvision|torchaudio)([^a-z0-9_.-]|$)' requirements.txt > /root/req.txt && pip install -r /root/req.txt`.

### 7.x Booting and cloning

- **"Boot failed" is usually the host, not you.** 「该主机空闲GPU不足」 means other tenants hold its cards. Either 克隆实例
  (same region, lands on a host with free GPUs, the source stays untouched) or 「无卡模式开机」 in the same dialog when only
  the disk is needed.
- **The clone dialog ticks only the system disk.** Tick 数据盘 (the URL then carries `copy_data_disk=1`), or the clone starts
  without the project.
- **Run scripts with `PYTHONPATH=<project root>`.** An editable install may point at an old copy of the repository, and
  `python some/script.py` imports from there while `python -c "import src"` looks fine.

### 7.y Console, transfers and the network path

- **`scripts/autodl_console.js`**: paste it into the browser tool's JavaScript runner in the logged-in console tab; `list`,
  `powerOff`, `powerOn`. It uses the page's own token, which is never printed or stored. "Is a GPU free?" comes from
  `gpu_idle_num` in the list, never from trying to boot: a request answered 「服务正忙」 may still be queued and executed, and
  each boot bills and restarts the 15-day clock. Identify a machine by its full `instance_uuid` and name. A no-GPU boot does
  not work through the API; use the row's 「无卡模式开机」.
- **Never click a menu entry by remembered position.** The last one under 「更多」 is 「释放实例」. Find it by its text.
- **Test the network before renting.** Some campus networks complete the TCP handshake on high ports and then pass nothing,
  so SSH stalls in the `banner exchange`. One attempt from the network you will use:
  `ssh -o ConnectTimeout=10 -p <port> <host> true`; bursts get the address refused. If it stalls, set up port-443 access:
  - **Named Cloudflare tunnel**, the main path. It may already be set up: if `security find-generic-password -s
    autodl-cf-access -a domain -w` prints a domain on your Mac, try `bash scripts/autodl_tunnel.sh ssh nXXX.<domain>` first (the
    service token is read from the same keychain entry and sent only to names under that domain). To add a machine:
    `bash scripts/autodl_tunnel_node.sh install` on the node. One tunnel per account; its token lies on the region's shared
    disk with `gateways.txt` beside it, so every machine that boots there joins by itself. It is the one key that may lie
    there: it can only join this tunnel. Sub-accounts with file storage see that disk too; if you have any, keep the token on
    each machine's own disk (`AUTODL_TUNNEL_TOKEN_FILE`). Each fixed name routes to that machine's gateway port and survives
    power cycles. GPU-mode RTX PRO 6000 containers reach no gateway: while only those run, keep one no-GPU machine on as the
    relay. The boot hook must not be named `zz-*` (AutoDL's `init.py` deletes those). http2 is far faster than QUIC here
    (13 s against 77 s for 2 MB). `ps` does not show the loops; use `bash scripts/autodl_tunnel_node.sh status`.
  - **Quick tunnel**, the fallback: no account, a new random name at every start, read from the shared disk
    (`bash scripts/autodl_tunnel_fs_name.sh install`; `ls /root/autodl-fs/tunnel-names/`). Any tunnelled machine is a jump host to
    the others, a fresh one's first login included (`bash scripts/autodl_tunnel.sh jump <name> <gateway> <port>`).
  - About 2 MB/s down; uploads through a quick tunnel crawl (52 KB/s). Move data by cloning with the data disk or by
    downloading on the node.
  - SSH times out while the console says 「运行中」: use the port-443 tunnel; a phone hotspot is the last resort. Whoever asks
    the user to change networks says in the same message when to switch back, and says so again at that moment.
- **No SSH at all.** The Jupyter page `/jupyter/tree` still moves files (`PUT /jupyter/api/contents/<path>` with the `_xsrf`
  cookie as `X-XSRFToken`; read back with `cache:"no-store"`) and opens a shell through its terminal websocket; a terminal
  line over 4096 bytes is corrupted silently, so send at most 2.4 KB at a time. A private HF bucket also works as a mailbox:
  the node polls for a request naming a script by its SHA-256 and writes its log back; delete bucket folder and token
  afterwards.
- **Measure the line before a big pull.** Cross-border speed varies between 0.26 and 5.5 MB/s within a day, six parallel
  streams are throttled to zero, and a connection dies after about 10 minutes or 1.5 GB. At 3 MB/s or more, pull now in
  segments of about 450 MB and restart a failed segment from scratch; under 1 MB/s, shut the machine down and try later.
  Trust only the SHA-256 of the joined file: two writers on one path leave a full-size corrupt one.
- **Plan by measured time per job, not by card type.** Two clones with the same card differed 1.45× because of the host's
  CPU.
- macOS ships openrsync, which rejects GNU options; use Homebrew's rsync.
- Whoever boots a machine says when it will be shut down and by whom. A machine that waits for the user is shut down first.

## 8. SETTINGS

For `scripts/node_run.sh.template`:

```sh
CODE=/root/autodl-tmp/<project>/code
RUNS=/root/autodl-tmp/<project>/active
PY=/root/miniconda3/bin/python
SETUP='source /etc/network_turbo'
STOP_CMD='/bin/sh /usr/bin/shutdown -h now'
export HF_HOME=/root/autodl-tmp/<project>/cache/huggingface NO_PROXY=localhost,127.0.0.1,.xethub.hf.co,xethub.hf.co
```

The wandb key goes to `/root/.wandb_key` on the machine's own disk over stdin; the shared disk's scanner blocks files that
look like keys (`references/run-remote/ssh_transport.md` §7).
