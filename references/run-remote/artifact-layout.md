# Folders on the node

```text
<fast disk>/<project>/
├── cache/                  downloads and framework caches; regenerable
├── active/<run-id>/        what a running job writes: checkpoints, logs, scratch renders
├── export/<run-id>/        a finished run, closed, never written again
└── quarantine/             failed attempts worth a look
```

AutoDL: the fast disk is `/root/autodl-tmp`. One run id, one folder, one writer. Copy finished runs, never `active/` as a whole.

A closed run holds what is needed to use and re-check it:

```text
export/<run-id>/
├── run.json                what it is: code commit, config, data and split identity, seed, how best.pth was chosen
├── config.yaml             the resolved configuration
├── train.csv               training history
├── best.pth                (last.pth optional; latest.pth, the resume anchor, stays in active/)
└── test/<test-id>/
    ├── metrics.json
    ├── results.parquet     one full-precision row per test sample
    └── vis/<condition>/<prediction|overlay>/<sample>.png
```

- Render the same fixed samples for every condition and method, at most 100 per test, chosen once per test set. The
  metrics always cover the whole test set. A roster ranked by score serves as illustration, not as typical examples.
- Hardware captures close separately under `export/hardware/<run-id>/`, naming the capture, the decode and the checkpoint
  they used, without copying weights. Where no ground truth exists, say so in `run.json` and report no accuracy.
- Build the folder beside its destination on the same disk, check that `best.pth` loads and every declared test is
  complete, then rename it into place. A changed byte means a new run id.
- Keep the best checkpoint and the resume anchor, at most three more.

A project that already has its own layout keeps it. Organizing a project's whole tree is `research-artifact-hygiene`.
