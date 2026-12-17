# Running many jobs at once

Parallel means more machines, never two jobs on one card. Independent runs each get their own machine; jobs that share one
follow each other in its queue (`scripts/node_run.sh.template`). Split the work by measured hours, not by job count, so that
the queues finish together.

## One name, one folder, one writer

Each job writes only to its own `RUNS/<name>/`, its own tracker run and its own log. Two queue lines with one name
overwrite each other's `best.pth`, and interleaved output cannot be separated afterwards. Reading the same data, code and
image is fine.

Give every machine the same copy of the node script and leave it alone while any queue runs; a fix goes into a new file
name. Adding lines at the end of a queue file is safe. To drop a job, put `#` in front of it.

"Skip it if `DONE` exists" looks only at the machine's own disk. Moving a job to another machine therefore means removing
its line from the first queue, or keeping `RUNS` on a disk both can see; otherwise both run it.

## A sweep, described once

```yaml
resources: {gpu: {name: A100, count: 1, memory: 24GB+}, disk: 100GB}   # a constraint, not a platform's product name
candidates: [autodl, china, runpod]                                    # in order of preference
run: "bash node_run.sh queue.txt"
```

Disk per machine = checkpoint size × jobs in its queue + scratch. Too little shows up in the last jobs, not the first.

## Afterwards

Compare the list of names in the queue files with the folders that came back: every training job has `DONE` (an `upload` line
never gets one), its hashes match, and its metrics file loads. "Queue finished" does not mean every job ran: a machine that died never reported. Rerun what is
missing with the same config; changing one job so that it passes ruins the comparison.
