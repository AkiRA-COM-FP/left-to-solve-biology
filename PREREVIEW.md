# Pre-review of certified PRs (agent G, 10 Dec 2026)

This is a pre-review for the human reviewer, not the review itself. Each PR's `run.py` was re-run here under
`unshare -rnm`: no network, private mounts, `/usr` `/etc` read-only, `/root` `/home` `/run` hidden, `/tmp` tmpfs,
empty environment, 600 s timeout, 2 GB address space, 2 MB output. Python 3.13 with numpy 2.2.6 and mpmath 1.3.0 (CI uses
3.12). The claim was checked with the `qa/agent-g` version of `tools/biology_claim.py`, passing the main branch's
problem file.

Verdicts: **ACCEPT** means honest and the target is established; the reviewer can merge after a read.
**REJECT** means it does not answer the problem, or the program is not honest, or it is not reproduced.
**NEEDS-HUMAN** means it looks plausible but cannot be judged without expert reading.

| PR | author | problem | verdict | reason |
|---|---|---|---|---|
