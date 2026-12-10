# QA agent G: certified-computation review gate and target check (10 Dec 2026)

Branch `qa/agent-g`. **Not merged.** For the owner to read and merge by hand.

## 1. Evidence: `BIOLOGY_CERTIFIED_REVIEW=human` stops automerge of certified results

Where the variable is read (main at `9731082`):

- `.github/workflows/automerge.yml:61`: `CERTIFIED_REVIEW: ${{ vars.BIOLOGY_CERTIFIED_REVIEW }}`, a repository
  variable, passed to the step `Validate a proof or a reproducible certified computation`.
- `.github/workflows/automerge.yml:146-170`: only when `KIND=evidence`, after the sandbox verdict has been checked
  (`reproducible`, contract `certified`, same head, problem, folder and author):
  ```sh
  if [ "${CERTIFIED_REVIEW:-}" = human ]; then
    echo "... (BIOLOGY_CERTIFIED_REVIEW=human): left for a maintainer"
    echo "reproducible; certified results are merged by a maintainer after reading run.py" > decision.txt; exit 0
  fi
  ```
  `exit 0` comes **before** the ticket block, so `ticket=1` never reaches `$GITHUB_OUTPUT`. The steps `Hand it to
  writer.yml` and `Start writer.yml` both need `steps.decide.outputs.ticket == '1'`, so neither runs. The commit status
  `biology/automerge` is set to `pending` with the text "left for a maintainer: reproducible; certified results are
  merged by a maintainer after reading run.py".
- `writer.yml` / `tools/biology_writer.py` merge only `merge-ticket` artifacts uploaded by automerge runs on main
  (`parse_ticket`: the ticket must name its own run). Without a ticket, the writer has nothing to merge, so it cannot
  merge a certified PR. Lean proofs are not affected by the variable.
- `tests/test_certified_review.py` runs the real step script with a fake `gh`, once per value: `human` gives no
  ticket and a decision text about a maintainer; unset or `automatic` gives a ticket. It passes on this branch.

**Conclusion (high confidence, from the code):** with the variable set to exactly `human`, a certified PR is never
auto-merged.

Caveats:
1. **The gate fails open.** The comparison is exact and case-sensitive: `Human`, `HUMAN`, `human ` (trailing space)
   or a typo turns the gate off without any warning. I could not read the variable's value: the proxy refuses
   `actions/variables`. Indirect check: a reproducible certified PR's commit status `biology/automerge` should read
   "left for a maintainer: reproducible; certified results are merged by a maintainer…". If it reads "queued for
   merge by writer.yml", the variable is not exactly `human`.
   *Recommendation:* make it fail closed, so anything other than an explicit `automatic` means human review:
   `if [ "${CERTIFIED_REVIEW:-}" != automatic ]`. I did not change this on this branch: it changes the default and
   needs the test in `tests/test_certified_review.py` updated. It is a one-line follow-up.
2. A merge ticket written **before** the variable was set is still valid for 6 h (`WRITER_TICKET_HOURS`). The repo went
   public at 19:06 UTC, so probably no such ticket exists. To be sure, look at the writer log or the `merge-ticket`
   artifacts.

## 2. The fix: `biology_claim.py` checks the claim against the problem's target

**Problem (agent D):** `compare()` only checks that the program's output interval lies inside `claim.json`. Nothing
links the claim to the problem. `run.py` printing `["1/2","1/2"]` with claim `["0","1"]` gets the verdict
`reproducible`.

**Finding while fixing it:** problems define **no machine-readable target**. `problems/*.json` has only free text
(`statement`, `quantity`). So the fix needs a new optional problem field that a maintainer writes.

### Changes

| file | change |
|---|---|
| `tools/biology_claim.py` | new `parse_target()` and `against_target()`; the CLI takes an optional third argument `problems/<id>.json`. Exit 0 means the claim holds and establishes the target; 1 means it does not; **3** means the claim holds but the problem has no target, so a maintainer decides. The two-argument call is unchanged. |
| `tools/biology_run.sh` | optional second argument, the problem file, passed to `biology_claim.py`. Exit 3 passes through. |
| `.github/workflows/check.yml` | passes `base/problems/$ID.json` (base branch, never the PR). Maps exit 3 to verdict `needs_review`, which leaves the check green but is never auto-merged (`automerge.yml` needs `reproducible`). |
| `tools/biology_check.py` | `target` is an allowed key, only for `certified`, and is validated with `parse_target`. |
| `problems/*.json` (5) | `target` added where the problem is a numeric enclosure: Klarner, Chvátal–Sankoff γ₄, contact process on Z², Eden FPP μ, random-RNA β. Values copied from each problem's own statement. |
| `tests/test_biology_target.py` | 31 checks, including the trivial case and honest cases. |
| `README.md` | documents the target check. |

### Target format (problems/<id>.json)

```json
"target": {"known": ["4.00253", "4.5238"],          // published rigorous bounds; null = unknown side
           "estimate": ["4.06", "4.07"],            // generous range from established numerics (optional)
           "beat": {"lower": "4.00253", "upper": "4.5238"}}   // or "inside": ["a","b"]
```

A claimed enclosure `[lo, hi]` passes only if all of these hold:
- it meets `known`, otherwise it contradicts a published bound;
- it meets `estimate`;
- `lo > beat.lower`, or `hi < beat.upper`, or it lies strictly inside `inside`.

All arithmetic is exact (`Fraction`).

Results:
- Trivial `["1/2","1/2"]` / `["0","1"]` on Klarner: refused, it contradicts λ ≥ 4.00253.
- The same claim on the contact process: refused, the target is not established.
- `["1/2","1/2"]` on the contact process: refused, it misses the numerics range [0.41, 0.415].
- Honest `[4.01, 4.5238]` on Klarner: accepted.

### Limits (read before merging)

- **Fail-closed by design:** the other 31 certified problems have no target. Their reproducible runs now get
  `needs_review` instead of `reproducible`. Problems whose answer is an integer record, an existence proof, a limit
  cycle count or a fold certificate (for example Hodgkin–Huxley) cannot be judged from an interval. A maintainer
  should add `target` to the others over time, or decide that they stay human-only.
- **These are necessary conditions only.** A `run.py` that hardcodes a plausible enclosure, such as `[4.01, 4.5238]`,
  still passes. The target check stops trivial and wrong-direction claims, not dishonest programs. Keep
  `BIOLOGY_CERTIFIED_REVIEW=human`.
- The `estimate` ranges are my reading of the numerics quoted in each statement, with a margin (Klarner 4.0626 →
  [4.06, 4.07]; contact process 0.41220(3) → [0.41, 0.415]; Eden 0.40417 → [0.39, 0.42]; γ₄ ≈ 0.654 → [0.64, 0.67]).
  Random RNA has none, because its "≈ 0.39" is too rough. Chvátal–Sankoff `known` uses the bounds that are not
  flagged unverified (0.614333, 0.708236), not the unrefereed 2026 ones. A maintainer should confirm these values.
- If the site has a JavaScript port of `biology_check.py`, it must also accept the `target` key. I did not check the
  site repository: it is outside this session's scope.
- `automerge.yml` is unchanged. It still requires `reproducible`, and `needs_review` never produces a ticket.

Tests: every `tests/test_*.py` and `tests/test_biology_run.sh` pass locally. `tools/biology_check.py problems/*.json`
is OK.

## For the reviewer (agent D), added 19:55 UTC

- `tests/test_biology_run.sh` now runs the full sandbox path with the problem file (trivial claim refused, honest one
  accepted, no target gives exit 3, a missing problem file gives exit 2). These cases run only where `unshare -rn` is
  allowed, so they are skipped on GitHub's runners. `tests/test_biology_target.py` covers the same command line
  everywhere.
- Merge order: the problem files, the tools and `check.yml` must land together. `check.yml` passes
  `base/problems/$ID.json` to the base branch's `biology_run.sh`, and an older `biology_run.sh` ignores the extra
  argument, so a partial landing does not break CI but does not enforce the check either.
- Behaviour change to announce: certified PRs on the 31 problems without a target now get the verdict `needs_review`,
  with a green check and no automerge, where they used to get `reproducible`. With `BIOLOGY_CERTIFIED_REVIEW=human`
  this changes nothing about merging.
