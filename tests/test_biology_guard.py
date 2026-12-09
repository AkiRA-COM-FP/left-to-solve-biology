#!/usr/bin/env python3
"""tools/guard.py static checks (--static-only, no Lean). The denylist must catch every elaboration-time escape hatch:
guard.py is the only gate for a Lean proof that auto-merges to main, so code that runs at elaboration could print a
forged axiom report and exit before the real audit. Regression for `by_elab`, which the `elab` entry does not catch.
No network; writes only in a temp dir. Run: python3 -I tests/test_biology_guard.py"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
GUARD = os.path.join(ROOT, "tools", "guard.py")
FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


def guard_static(pid, body):
    """Run guard.py --static-only on proofs/<pid>.lean holding `body`, in a throw-away root. Returns the verdict dict."""
    with tempfile.TemporaryDirectory() as d:
        for sub in ("problems", "Statements", "proofs"):
            os.makedirs(os.path.join(d, sub))
        open(os.path.join(d, "problems", f"{pid}.json"), "w").write("{}")
        open(os.path.join(d, "Statements", f"{pid}.lean"), "w").write("def s := True\n")
        open(os.path.join(d, "proofs", f"{pid}.lean"), "w").write(body)
        r = subprocess.run([sys.executable, "-I", GUARD, "--static-only", "--root", d, f"proofs/{pid}.lean"],
                           capture_output=True, text=True)
        return json.loads(r.stdout)


PID = "ell-graph-suppressors-moran-bd"

v = guard_static(PID, "theorem demo : True := by trivial\n")
ok(v["verdict"] == "accepted", "a plain proof passes the static checks")

# the demonstrated gap: by_elab runs TermElabM/IO at elaboration; `elab` does not catch it (the leading `by_`)
for body in ("def demo : Nat := by_elab pure 1\n",
             "theorem demo : True := by_elab do pure ()\n",
             "def demo := by_elab\n  pure 1\n"):
    v = guard_static(PID, body)
    ok(v["verdict"] == "rejected" and "by_elab" in v["reason"], f"by_elab is refused ({body.splitlines()[0]!r})")

# the other elaboration-time doors are still refused
for w, body in [("run_cmd", "run_cmd pure ()\n"), ("elab", "elab \"x\" : term => pure default\n"),
                ("macro", "macro \"x\" : term => pure default\n"), ("#eval", "#eval 1\n"),
                ("native_decide", "theorem demo : True := by native_decide\n")]:
    v = guard_static(PID, body)
    ok(v["verdict"] == "rejected", f"{w} is refused")

# no false positive on identifiers that merely contain the substring, or on the tactic by_cases
for body in ("theorem demo (h : True) : True := by by_cases hp : True <;> trivial\n",
             "def elaborate := 1\nabbrev x := elaborate\ntheorem demo : True := trivial\n"):
    v = guard_static(PID, body)
    ok(v["verdict"] == "accepted", f"no false positive ({body.splitlines()[0]!r})")

print()
print("all passed (0 failures)" if not FAIL else f"FAILED ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
