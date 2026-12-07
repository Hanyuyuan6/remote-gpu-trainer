# Pre-flight review before a paper experiment (about 30 minutes)

Run this before the real run whose numbers go into a paper. Six checks, about five minutes each, reusing the
project's own checks. Report what was not covered; passing is not proof of scientific correctness.

1. **Data boundaries.** Read the actual split lists; check independent scenes or objects and cross-split
   content hashes (not file names); trace what preprocessing fits and model selection read. Fail: a forbidden
   object crosses splits, identical content leaks, or the test set feeds fitting or selection.
2. **One real sample end to end.** Follow sample -> measurement -> noise -> normalisation -> label -> loss;
   check units and magnitudes against a traceable source. Fail: misalignment, a hidden ground truth, a photon
   budget with no basis, or physical noise added at the wrong point.
3. **It actually learns.** On a fixed small subset, confirm gradients reach and update the parameters meant to
   train, and compare with a known-good curve. Fail: a broken gradient, frozen parameters or a wrong branch. A
   short run that has not fit yet is undecided, not a pass.
4. **Scoring is right.** Self-test the metric on ground truth, run the applicable traditional or constant
   baseline, hand-check a tiny case, and recompute from predictions saved and reloaded. Fail: metric
   definition, sample count, units or the recomputation disagree.
5. **The command that will really run.** Read back the resolved config; walk the stage switches,
   save-and-reload and validation it will use; align each condition the paper promises; confirm the heavy stages run
   on the GPU at a measured throughput (`references/training/throughput-profiling.md`). Fail: a promised
   condition (for example noise-free) is missing, the real data is replaced or shrunk, an uncounted
   operator is reported as zero compute, or a heavy stage silently runs on the CPU.

6. **The protocol you compare against.** Before a baseline or comparison runs, write one table: the original
   paper's protocol against ours, row by row (data split, preprocessing, metric definition, training budget,
   hyperparameters), and fix the reported setting and the test set in the config before any test score is
   seen. In computational imaging add three rows: the same forward model simulates and reconstructs (the
   inverse crime), every method is scored by one metric function (`data_range`, normalisation, cropping,
   registration), and the noise model is stated. A second model family checks the table against the paper and
   the code before the GPU run. Fail: a row differs and is not declared, the reported setting or test set was
   picked after seeing test scores, the inverse crime, or methods scored by different metric code.

If the project-audit skill is installed, record the six checks on the rented node as the run-through page that
project-audit `references/mapping-and-walkthrough.md` W3 describes, so the device and throughput on the page are real.
