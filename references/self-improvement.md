# Adding what a run taught you

A gotcha belongs in this skill when its cause is understood, it is reproduced or has a clear mechanism, and someone else
on the same platform or setup would hit it. A one-off failure that went away on retry does not.

| What you learned | Where it goes |
|---|---|
| This user's account, paths, habits | the agent's own memory, or the project's instructions file |
| A fact about one platform | `profiles/<platform>.md` section 7, or the section it corrects |
| True on any rented box | `references/run-remote/gotchas_universal.md` |
| A training failure | the matching file in `references/training/` |

Write it as symptom → cause → fix with a source link, show the user the text, and change the file once they agree. Keep
project names, hosts, addresses and keys out. Add a scenario to `evals/cases.jsonl` and run `python3 evals/run_evals.py`.
A general fix is worth an upstream pull request; offer it.

Prices, limits and billing verbs change. Re-read the provider's current page before any step that spends money or deletes
a disk, and correct the profile, with its `verified` month, when it is out of date.
