#!/usr/bin/env python3
"""Every action a workflow uses is pinned to a full commit SHA, never a movable tag (@v4): a retagged or compromised
action would otherwise run with this repository's tokens (writer.yml writes main; automerge.yml starts it). No network.
Run: python3 -I tests/test_biology_pins.py"""
import glob
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
FAIL = 0
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)", re.M)
n = 0
for p in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))):
    for ref in USES.findall(open(p, encoding="utf-8").read()):
        n += 1
        good = ref.startswith("./") or re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}", ref) is not None
        print(("ok   " if good else "FAIL ") + f"{os.path.basename(p)}: {ref}")
        FAIL += not good
if n == 0:
    print("FAIL no `uses:` found (the pattern is broken)")
    FAIL += 1
print()
print("all passed (0 failures)" if not FAIL else f"FAILED ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
