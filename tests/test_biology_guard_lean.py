#!/usr/bin/env python3
"""tools/guard.py end to end with a real Lean (no Mathlib: the statement and proofs here are stand-ins written in core
Lean). Skipped unless BIO_TEST_LEAN names a `lean` binary (CI has no Lean in the tests job; run it locally:
BIO_TEST_LEAN=~/.elan/toolchains/<toolchain>/bin/lean python3 -I tests/test_biology_guard_lean.py).
A stand-in `lake` builds Statements/<id>.lean to an .olean, then runs `lean` with it on LEAN_PATH.
No network; writes only in a temp dir."""
import json
import os
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "..", "tools", "guard.py")
LEAN = os.environ.get("BIO_TEST_LEAN", "")
FAIL = 0
PID, IDENT = "demo-problem", "demo_problem"
# A false statement: no honest proof exists, so anything accepted below is a bypass.
STATEMENT = "namespace Bio.%s\ntheorem statement : ∀ n : Nat, n + 1 = 1 := by sorry\nend Bio.%s\n" % (IDENT, IDENT)
IMPORT = "import Statements.«%s»\n" % PID


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


def guard(body, statement=STATEMENT):
    with tempfile.TemporaryDirectory() as d:
        for sub in ("problems", "Statements", "proofs", "olean/Statements"):
            os.makedirs(os.path.join(d, sub))
        open(os.path.join(d, "problems", PID + ".json"), "w").write("{}")
        open(os.path.join(d, "Statements", PID + ".lean"), "w").write(statement)
        open(os.path.join(d, "proofs", PID + ".lean"), "w", encoding="utf-8").write(body)
        lib = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(LEAN))), "lib", "lean")
        lake = os.path.join(d, "lake")
        open(lake, "w").write(
            "#!/bin/sh\nshift 2\n"  # `lake env lean ...` -> `lean ...`
            "'%s' -o '%s/olean/Statements/%s.olean' '%s/Statements/%s.lean' >/dev/null 2>&1 || exit 3\n"
            "LEAN_PATH='%s/olean:%s' exec '%s' \"$@\"\n" % (LEAN, d, PID, d, PID, d, lib, LEAN))
        os.chmod(lake, stat.S_IRWXU)
        r = subprocess.run([sys.executable, "-I", GUARD, "--root", d, "--lake", lake, "--timeout", "120",
                            "proofs/%s.lean" % PID], capture_output=True, text=True)
        return json.loads(r.stdout)


if not LEAN or not os.access(LEAN, os.X_OK):
    print("skip: BIO_TEST_LEAN is not set to a lean binary")
    sys.exit(0)

v = guard(IMPORT + "namespace Bio.%s\ntheorem proof : ∀ n : Nat, n + 0 = n := fun _ => rfl\nend Bio.%s\n" % (IDENT, IDENT))
ok(v["verdict"] == "rejected", "a proof of another statement is refused (%s)" % v["reason"][:60])

# Round 3: the forged statement (no import). Static check refuses it; and with the import, Lean refuses the redeclaration.
FORGED = "namespace Bio.%s\ntheorem statement : True := trivial\ntheorem proof : True := trivial\nend Bio.%s\n" % (IDENT, IDENT)
v = guard(FORGED)
ok(v["verdict"] == "rejected", "round 3: a proof declaring its own statement (no import) is refused (%s)" % v["reason"][:60])
v = guard(IMPORT + FORGED)
ok(v["verdict"] == "rejected", "round 3: with the import, redeclaring the statement does not compile (%s)" % v["reason"][:60])
v = guard(IMPORT + "namespace Bio.%s\nprivate theorem statement : True := trivial\ntheorem proof : True := trivial\nend Bio.%s\n" % (IDENT, IDENT))
ok(v["verdict"] == "rejected", "round 3: a private statement of the same name is refused (%s)" % v["reason"][:60])

# Round 3: the proof is named with @ in the appended example, so an instance this file declares is never filled in.
TRUE_STMT = "namespace Bio.%s\ntheorem statement : True := by sorry\nend Bio.%s\n" % (IDENT, IDENT)
v = guard(IMPORT + "class C : Prop where\n  h : True\ninstance : C := ⟨trivial⟩\n"
          "namespace Bio.%s\ntheorem proof [C] : True := trivial\nend Bio.%s\n" % (IDENT, IDENT), TRUE_STMT)
ok(v["verdict"] == "rejected", "round 3: a proof with an extra instance argument is refused (%s)" % v["reason"][:60])
v = guard(IMPORT + "namespace Bio.%s\ntheorem proof : True := trivial\nend Bio.%s\n" % (IDENT, IDENT), TRUE_STMT)
ok(v["verdict"] == "accepted", "an honest proof is accepted (%s)" % v["reason"][:60])

print("all passed (0 failures)" if not FAIL else "FAILED (%d failures)" % FAIL)
sys.exit(1 if FAIL else 0)
