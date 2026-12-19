# remote-gpu-trainer

[![evals](https://github.com/Hanyuyuan6/remote-gpu-trainer/actions/workflows/evals.yml/badge.svg)](https://github.com/Hanyuyuan6/remote-gpu-trainer/actions/workflows/evals.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**Give your coding agent an experiment and a budget. It runs the experiment on rented GPUs, unattended, and brings back results that hold up.**

English · [中文](#中文)

remote-gpu-trainer is an [Agent Skill](https://agentskills.io) for Claude Code, Codex, Cursor, Gemini CLI and GitHub Copilot. You approve the goal, the budget and the kind of machine once. The agent rehearses the job on your CPU, then launches it on the machine as a run that finishes on its own. On AutoDL, where a stop ends the GPU bill and keeps the disks, the machine then powers itself off; elsewhere the agent ends the rental once the results are verified and you agree. It checks the numbers the way a reviewer would and verifies the checkpoints it delivers before the machine is released. It asks you again only when cost, protocol, scope or publication would change, or before a step that cannot be undone.

It works on AutoDL, RunPod, vast.ai, Lambda, Paperspace, four other Chinese GPU clouds, and any machine you can SSH into, your own included.

## Install

Paste this into your coding agent:

```text
Install the remote-gpu-trainer agent skill. Read
https://raw.githubusercontent.com/Hanyuyuan6/remote-gpu-trainer/main/README.md
and follow its "For AI agents" section for this host. Then tell me
where you installed it and how you confirmed it loaded.
```

Or clone it yourself, into `~/.claude/skills/` for Claude Code or `~/.agents/skills/` for the other hosts:

```sh
git clone https://github.com/Hanyuyuan6/remote-gpu-trainer.git ~/.claude/skills/remote-gpu-trainer
```

Then ask in plain words; the skill loads when the task matches.

- "Train `configs/base.yaml` on AutoDL within ¥300 and bring back the best checkpoint."
- "Run these four ablations in parallel and tell me which differences are real."
- "My RunPod spot Pod died at epoch 12. Resume it without losing progress."
- "The loss went NaN after I switched to bf16. Find out why."
- "I'm done on Lambda. Pull everything back, verify it, and tell me what `terminate` will delete."

## What the agent does differently

### The run finishes without you

A paid GPU should never sit idle waiting for a chat reply. Once launched, the node works through its own chain (`scripts/node_run.sh.template`) without waiting for one: a dead-man timer that shuts it down if the job overruns, a GPU and disk probe, the queue of runs, hashes of the results, and power-off. Timer and power-off work on AutoDL; the other profiles leave them off, because a stop there loses the disk or keeps billing. The same command resumes after a crash. One watcher per run wakes the agent only for a real change: the run ends, stalls, needs your decision or reaches an agreed check-in. Its status line puts the metric next to a reference run at the same epoch and says how old the data is, because a live process is not proof that the model is learning.

### Problems surface while they are cheap

The exact launch command first runs on CPU with tiny data, through every stage switch, save, validation, test and export. On one real batch, `scripts/preflight_audit.py` checks that raw inputs are finite with a median RMS between 0.01 and 10, and that the median input spread of each normalization layer is at least ten times its eps. Before the long run, the agent times about 50 steps and fixes the data pipeline if the GPU spends more than a fifth of its time waiting for data. Independent runs get their own machines and run in parallel.

### A finished run is not yet a result

Before an experiment whose numbers go into a paper, the agent spends about 30 minutes on six checks: the data boundaries, one sample traced end to end, that the model actually learns, that the metric is scored correctly, that the command about to run delivers every condition the paper promises, and that each comparison follows the original paper's protocol row by row, with the reported setting and test set fixed before any test score is seen. Afterwards it states seeds, changes one variable at a time when it attributes a cause, gives competing methods the same tuning budget, and probes leakage and variance. A matching hash proves the file is the same, a safe load proves the checkpoint is intact, and a fresh evaluation proves the metric; none stands in for another. `scripts/reconcile.py` checks the metric values quoted in your paper or slides against the evidence file.

### Nothing is lost, leaked or billed by surprise

Releasing a machine usually deletes its disk. The agent releases nothing until the checkpoints it delivers have been read back somewhere independent, hashed, loaded and re-scored, and you have said yes. It also knows which action actually stops the meter on each platform:

| Platform | What stops the meter | Watch out for |
|---|---|---|
| AutoDL | Shut down (关机) stops GPU billing and keeps the disks | A stopped instance is released after 15 days; release (释放) deletes the data disk |
| RunPod | `terminate`; only a network or global volume survives, and it keeps billing | A stopped Pod loses its container disk, bills its volume at 2× and may restart with zero GPUs |
| vast.ai | `destroy`; a separate volume survives and bills until deleted | A stopped instance bills its disk indefinitely; bandwidth bills in every state |
| Lambda | `terminate`, which wipes the local NVMe | No stop state; `sudo shutdown` keeps billing; NFS bills until deleted |
| Paperspace | Shutting down stops compute only | Storage, static public IPs and snapshots keep billing while it is off; destroying the machine deletes its files and its snapshots |
| Gpushare, Matpool, Featurize, LanRui | Differs per platform | Gpushare releases a stopped instance after 10 days; LanRui bills the data disk while stopped |
| Any rented SSH machine | You, by hand | Nothing reclaims a forgotten machine; it bills around the clock |

Before any billing or teardown step, the agent re-reads the provider's current docs. Your provider, tracker and model-hub keys stay in environment variables or files and reach the machine through stdin, never through a command line, a log or a shared disk.

## What's inside

```text
SKILL.md      the lifecycle (run, verify, deliver) and a router to the rest
profiles/     per-platform facts, from launch and storage to teardown and billing;
              machines of your own go in profiles/my-machines.md, a file you
              write and the agent reads first
references/   training failures by symptom (OOM, NaN, hangs, resume, speed),
              remote operations, checks on results
scripts/      the unattended node run, pre-flight audit, number reconciliation,
              AutoDL console
evals/        scenarios that CI checks on each push to main
```

The agent starts from `SKILL.md` and opens only the profile and references that the current step needs.

## Status and limits

Only the AutoDL profile comes from the author's own runs. The other profiles are built from official documentation, community reports and gotchas that contributors hit on live machines. CI checks that each scenario in [`evals/cases.jsonl`](evals/cases.jsonl) still points to its answer. On 2026-12-15 a fresh agent that started from `SKILL.md` answered eight questions from real campaigns and opened about half the text the previous version needed ([details](evals/README.md)).

The skill drives `torchrun`, `accelerate` and DeepSpeed rather than replacing them. It does not compare prices across clouds or fail over spot instances; use SkyPilot or dstack for that, and this skill so that the run they recover resumes real progress.

## Contributing

Outside contributions get merged: [PR #6](https://github.com/Hanyuyuan6/remote-gpu-trainer/pull/6) by [@hector25](https://github.com/hector25) added teardown and billing gotchas for RunPod, vast.ai and Lambda. A new gotcha needs a known root cause, a reproduction or a clear mechanism, and a source. Write it as symptom → cause → fix (the full bar is in [`references/self-improvement.md`](references/self-improvement.md)), add a scenario to `evals/cases.jsonl`, and run `python3 evals/run_evals.py`. Keep examples generic: no real project names, hosts, IPs or keys. Report vulnerabilities privately, as [SECURITY.md](https://github.com/Hanyuyuan6/remote-gpu-trainer/blob/main/SECURITY.md) describes.

<details>
<summary><b>For AI agents</b>: install and confirm</summary>

Work through these steps in order, then report to the user.

#### 1. Find the skills directory

| Host | User skills directory |
|---|---|
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/` |
| [OpenAI Codex](https://learn.chatgpt.com/docs/build-skills) | `~/.agents/skills/` |
| [Cursor](https://cursor.com/docs/skills) | `~/.agents/skills/` |
| [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md) | `~/.agents/skills/` |
| [GitHub Copilot](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) | `~/.agents/skills/` |

If you are unsure which host you are, Claude Code sets `CLAUDECODE=1` and Gemini CLI sets `GEMINI_CLI=1` in the shells they start; otherwise ask. At user level, Claude Code reads only `~/.claude/skills/` and Codex only `~/.agents/skills/`, so a user of both needs both copies. Cursor and VS Code also read `~/.claude/skills/`. Cloud agents do not read these local folders.

#### 2. Install or update

This block clones on the first run and fast-forwards after, so it is safe to repeat.

```sh
SKILLS_DIR="$HOME/.agents/skills"   # "$HOME/.claude/skills" for Claude Code
if [ -d "$SKILLS_DIR/remote-gpu-trainer/.git" ]; then
  git -C "$SKILLS_DIR/remote-gpu-trainer" pull --ff-only
else
  git clone https://github.com/Hanyuyuan6/remote-gpu-trainer.git \
    "$SKILLS_DIR/remote-gpu-trainer"
fi
```

Keep the folder name exactly `remote-gpu-trainer`; the Agent Skills spec requires it to match the skill's `name`. If a non-empty folder of that name exists and is not a git clone, ask the user before replacing it. Without git, download `https://github.com/Hanyuyuan6/remote-gpu-trainer/archive/refs/heads/main.tar.gz`, extract it into the skills directory and rename `remote-gpu-trainer-main` to `remote-gpu-trainer`. Keep project facts in the project's own instructions rather than in the installed copy; a fix worth sharing goes upstream as a pull request once the user agrees.

#### 3. Confirm it loaded

`python3 "<install path>/evals/run_evals.py"` (an absolute path: `~` inside quotes is not expanded) needs only Python 3 and changes nothing. It should exit with status 0 and print `N/N cases reachable` with both numbers equal, then `links ok`. Then confirm the host sees the skill: `/skills` in Claude Code (run `/reload-skills` first if the folder is new), `$` or `/skills` in Codex (restart Codex if it is missing), `/skills list` in Gemini CLI, `/skills` in VS Code chat, and the skill list or a restart elsewhere. Tell the user the install path and, for a git install, the commit from `git -C "<install path>" rev-parse --short HEAD`.

</details>

## 中文

**把实验和预算交给编程 agent，它在租来的 GPU 上无人值守地跑完，带回经得起推敲的结果。**

remote-gpu-trainer 是一个 Agent Skill，适用于 Claude Code、Codex、Cursor、Gemini CLI 和 GitHub Copilot。目标、预算和机型你批一次，agent 先在本机 CPU 上把启动命令完整预演一遍，再开机、启动；节点自己跑完，不需要开着对话守着。AutoDL 关机就停掉显卡计费、磁盘还在，所以跑完会自己关机；别的平台由 agent 核完结果、你点头之后再退掉机器。跑完以后，它像审稿人一样核对数字，并在释放机器之前把要交付的 checkpoint 核验一遍。只有花费、实验协议、范围或要发布的内容会变，或者要做撤不回的操作时，它才会再问你。

- 不用守着：启动之后，节点自己按顺序设好超时自动关机、检查显卡和磁盘、跑完队列、算好结果的哈希、关机，全程不等对话回复；定时和关机用在 AutoDL 上，别的平台停机会丢盘或照样计费，默认不开。每个 run 只有一个监视器，只在 run 结束、卡住、需要你决定或到了约定的检查点时才叫醒 agent。
- 问题出在还便宜的时候：先在 CPU 上走完每一次保存、验证和导出；用一个真实 batch 检查原始输入有限、均方根的中位数在 0.01 到 10 之间，每个归一化层输入离散程度的中位数至少是 eps 的十倍；正式长跑之前先测约 50 步，GPU 超过两成的时间在等数据，就先修数据管道；互不依赖的 run 分到不同机器上并行。
- 跑完不等于有结果：投稿实验正式跑之前，先花约 30 分钟做六项预检（第六项：对比实验逐行对照原论文的协议，主报设置和测试集在看到任何测试分数之前定死）；之后报种子，归因时一次只改一个变量，对比的方法给同样的调参预算，查泄漏和方差。哈希一致只证明文件相同，安全加载只证明 checkpoint 完好，重新评测才证明指标，三者不能互相代替。
- 不丢数据、不泄密、不白花钱：要交付的 checkpoint 读回到独立位置、核过哈希、加载并重算指标，你点头之后才释放。每个平台哪个操作才真正停止计费，它都知道；比如 AutoDL 关机 15 天后自动释放，释放会删掉数据盘，只有 `/root/autodl-fs` 会保留。平台、实验跟踪和模型库的密钥只放在环境变量或文件里，经 stdin 传到机器上，不进命令行、日志或共享盘。

支持 AutoDL、恒源云、矩池云、Featurize、揽睿星舟、RunPod、vast.ai、Lambda、Paperspace，以及任何能 SSH 登录的机器。国内网络的常见问题，比如 AutoDL 学术加速、HF 镜像，都有现成的处理步骤；校园网只放行 22 和 443 端口时 SSH 为什么卡住、该换哪条路，也写清楚了。你自己已有的机器写进 `profiles/my-machines.md`，agent 会先读它。

安装：把 [Install](#install) 里那段提示词贴给你的 agent；或者克隆到 `~/.claude/skills/remote-gpu-trainer`（Claude Code）或 `~/.agents/skills/remote-gpu-trainer`（其他 agent）。

## License

MIT; see [LICENSE](LICENSE). Copyright (c) 2026 Yuyuan Han. This is an independent project, not affiliated with any platform named here.

## Citing

A link back is plenty. For a formal reference:

```bibtex
@software{han_remote_gpu_trainer_2026,
  author = {Han, Yuyuan},
  title  = {remote-gpu-trainer: an Agent Skill for the DL experiment lifecycle on owned or rented GPUs},
  year   = {2026},
  url    = {https://github.com/Hanyuyuan6/remote-gpu-trainer}
}
```
