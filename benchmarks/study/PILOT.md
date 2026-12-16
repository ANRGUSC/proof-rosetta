# Four-track development pilot

These are verification and measurement controls for [four familiar subgoals](pilot.json) from TINA and the Markov project. There are two exposed papers in **one** connected family. Handwritten readings embed Lean fragments. Nothing in this trial tests free-form translation of natural mathematical prose, generalization to unseen papers, human-assessed correspondence or reduction in LLM expenditure. Generators receive no proof bodies, paper retrieval database, previous search history or model. Paper preparation and software development are outside the measurements.

## Scheduling amendment

One [initial manifest](evidence/initial/manifest.json) specified separate statement/proof checks for each cell. Its first six observations include all four correspondence cells and both controlled manuscript-to-proof cells. There was heavy concurrent Lean work. The first integrated cell spent 182.81 of 221.69 seconds on statement checks alone. The other reached its 240-second cap before completing verification. Both observations remain in the denominator. No rejected batch was replayed for credit.

At that boundary we interrupted the original schedule before recording any proof-only or translation-only cell. Before launching the replacements we froze two new manifests. The [proof run](evidence/shared/manifest.json) uses one Gate 1 and one Gate 2 for all four paper-arm cells, with isolated generators and a pooled 960-second budget. The [translation run](evidence/translation/manifest.json) keeps the two separate 240-second cells. The case inventory, arms, compiler, verifier, seeds and thread settings agree exactly. This change limits inference. Do not pool the three runs as a single prespecified experiment, compare wall times across tracks or attribute shared audit costs to individual arms. There is no confidence interval for one family.

## Measurements

* **Locked proofs.** Stock Lean `grind` and the pre-change adaptive sweep each verified **4/4** through both gates. The shared run took 714.37 s wall, 211.97 CPU seconds and peaked at 1,037,576 KiB for one process. Statement auditing took 500.05 s and proof auditing took 124.66 s. The stock generator ran for 79.71 s on Markov and 3.41 s on TINA, versus 3.08 and 3.24 s respectively for the adaptive sweep. The first cell was an extreme outlier on a heavily loaded host. The results do not establish a speedup. No generated prerequisite was reused in this independent-fragment trial.
* **Translation.** The existing parser translated all four controlled readings into propositions accepted by fresh Lean as definitionally equal to the hidden references. Median wall time per two-claim cell was 1.74 s.
* **Correspondence.** Treating a clean risk scan as a match classified 3/4 pairs correctly. A warning about an implication rejected a correct binder renaming. Parsing the controlled reading and attempting definitional equality classified 4/4 correctly. Both caught the inclusive endpoint substituted for a strict one and the changed universal quantifier. The latter modification makes a different but still true theorem. Median wall time per two-claim batch was 0.39 s for flags and 16.53 s with Lean. These two negative controls set no general bound on false acceptance.
* **Integrated fragments.** Both generated Markov statements passed the independent definitional checks. Both generated proofs passed fresh statement-bound audits. The recorded axiom closures contain only `propext` and `Quot.sound`. The successful cell spent 1.92 s generating and 36.84 s verifying after statement checks. The TINA timeout earned 0/2. Total 2/4. No full paper, witness or human faithfulness score is claimed.

## Evidence and reruns

Run `python benchmarks/study/pilot_report.py` to validate the original subset, inventory agreement and shared generator checkpoints and recalculate the summaries. The intentionally incomplete initial schedule is rejected by the ordinary `summarize` command. The initial manifest predates the option to pool audits and the tighter artifact screening. It records the exact source hashes used. To regenerate individual tracks on the current checkout, run the following from the repository root with matching Lean/Lake and a fresh private output directory. The first two separate track locks will be new versions.

```sh
out=$(mktemp -d)
for track in correspondence paper proof translation
do
    extra=
    if [ "$track" = proof ]; then extra=--shared-audit; fi
    python benchmarks/study/prepare.py --pilot-track "$track" $extra "$out/$track.json"
    python benchmarks/study/run.py freeze "$out/$track.json" "$out/$track.lock"
    python benchmarks/study/run.py run "$out/$track.lock" "$out/$track"
    python benchmarks/study/run.py summarize "$out/$track"
done
```
