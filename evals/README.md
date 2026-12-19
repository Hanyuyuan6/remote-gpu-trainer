# Evals: does the skill lead to the right answer?

[`cases.jsonl`](cases.jsonl) holds realistic situations from every part of the skill.

```bash
python3 evals/run_evals.py        # exits 1 if a scenario lost its answer or a page points at a missing file
```

That check is structural: each `expect_files` exists and each `expect_ids` is still a heading there. It does not show that
an agent finds the way, or that a platform fact is true today.

**With an agent.** Give a fresh agent the skill folder and one `prompt`, let it start from `SKILL.md` and open only what the
routing names, and grade its answer against `must_cover`.

**Last run, 2026-12-15.** Eight questions from real campaigns (a GPU at 35 %, six ablations overnight, a log that stopped,
"shut it down but keep the data", a budget that ends while the curve still rises, noise added on the wrong side of the
normalisation, a 40 GB pull that keeps dying, SSH blocked by a campus network), each answered by two fresh agents: one had
the previous version, one had this one. Both sets of answers could be acted on as they stood. This version got there with 23
files (268 KB) instead of 41 (538 KB). It missed one thing: a way into the machine that the user had set up before;
that now has a place, `profiles/my-machines.md`, which is read first.

**A new case** is one JSON object per line: `id`, `prompt` (the situation in the user's words), `expect_files`, optional
`expect_ids` (for pages with `### O7`-style headings) and `must_cover`.
