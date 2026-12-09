#!/usr/bin/env python3
"""A proof is merged only against the statement it was checked with (round 4):
  - check.yml's route step: a pull request (or a push) that changes Statements/<id>.lean also checks proofs/<id>.lean
    again when one exists;
  - check.yml's compile step records, per accepted proof, the sha256 of the Statements/<id>.lean it was compiled
    against (artifact lean-verdict); automerge.yml hands a proof to the writer only while main still has that text.
Runs the steps' scripts, taken from the workflow files, on throwaway repositories. No network, no Lean.
Run: python3 -I tests/test_statement_recheck.py. Every statement and proof here is a clearly marked EXAMPLE."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


def step_script(wf, name):
    lines = open(os.path.join(ROOT, ".github", "workflows", wf), encoding="utf-8").read().splitlines()
    i = next(n for n, l in enumerate(lines) if l.strip() == f"- name: {name}")
    j = next(n for n in range(i, len(lines)) if lines[n].strip() == "run: |")
    ind = len(lines[j + 1]) - len(lines[j + 1].lstrip())
    out = []
    for l in lines[j + 1:]:
        if l.strip() and len(l) - len(l.lstrip()) < ind:
            break
        out.append(l[ind:])
    return "\n".join(out) + "\n"


def git(root, *a):
    return subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True,
                          capture_output=True, text=True).stdout


def write(root, path, text):
    os.makedirs(os.path.dirname(os.path.join(root, path)) or root, exist_ok=True)
    with open(os.path.join(root, path), "w", encoding="utf-8") as f:
        f.write(text)


PID = next(f[:-5] for f in sorted(os.listdir(os.path.join(ROOT, "problems")))
           if json.load(open(os.path.join(ROOT, "problems", f), encoding="utf-8"))["verify"] == "lean")
IDENT = PID.replace("-", "_")
STMT_OLD = f"-- EXAMPLE statement\nimport Mathlib\nnamespace Bio.{IDENT}\ntheorem statement : True := sorry\nend Bio.{IDENT}\n"
STMT_NEW = f"-- EXAMPLE statement, corrected\nimport Mathlib\nnamespace Bio.{IDENT}\ntheorem statement : 1 = 1 := sorry\nend Bio.{IDENT}\n"
PROOF = f"-- EXAMPLE proof\nimport Statements.«{PID}»\nnamespace Bio.{IDENT}\ntheorem proof : True := trivial\nend Bio.{IDENT}\n"

# --- route: a changed statement brings its proof back into the files to check
route = step_script("check.yml", "Files, names and cheap checks")
with tempfile.TemporaryDirectory() as tmp:
    pr = os.path.join(tmp, "pr")
    os.makedirs(pr)
    git(pr, "init", "-q", "-b", "main")
    shutil.copytree(os.path.join(ROOT, "tools"), os.path.join(pr, "tools"))
    shutil.copytree(os.path.join(ROOT, "problems"), os.path.join(pr, "problems"))
    write(pr, f"Statements/{PID}.lean", STMT_OLD)
    write(pr, f"proofs/{PID}.lean", PROOF)
    git(pr, "add", "-A"); git(pr, "commit", "-q", "-m", "base")
    git(pr, "checkout", "-q", "-b", "fix")
    write(pr, f"Statements/{PID}.lean", STMT_NEW)
    git(pr, "add", "-A"); git(pr, "commit", "-q", "-m", "statement fixed")
    git(pr, "checkout", "-q", "main"); git(pr, "merge", "-q", "--no-ff", "-m", "merge", "fix")  # HEAD^1 is the base

    def run_route(event):
        out = os.path.join(tmp, f"out-{event}")
        open(out, "w").close()
        env = dict(os.environ, EVENT=event, BEFORE="", TITLE="EXAMPLE", AUTHOR="alice", GITHUB_OUTPUT=out)
        for d in ("base",):
            shutil.rmtree(os.path.join(tmp, d), ignore_errors=True)
        p = subprocess.run(["bash", "-c", route], cwd=tmp, env=env, capture_output=True, text=True)
        outputs = dict(l.split("=", 1) for l in open(out).read().splitlines() if "=" in l)
        return p, outputs

    p, outs = run_route("pull_request")
    ok(p.returncode == 0, "route runs on a pull request changing a statement" + ("" if p.returncode == 0 else f": {(p.stdout + p.stderr)[-400:]}"))
    ok(outs.get("lean", "").split() == [f"Statements/{PID}.lean", f"proofs/{PID}.lean"],
       f"the statement's existing proof is checked again, after the statement (got {outs.get('lean')!r})")
    # a pull request changing a proof only: nothing added
    git(pr, "checkout", "-q", "-B", "only-proof", "main~1")
    git(pr, "checkout", "-q", "-b", "p2")
    write(pr, f"proofs/{PID}.lean", PROOF.replace("EXAMPLE proof", "EXAMPLE proof, again"))
    git(pr, "add", "-A"); git(pr, "commit", "-q", "-m", "proof")
    git(pr, "checkout", "-q", "only-proof"); git(pr, "merge", "-q", "--no-ff", "-m", "merge", "p2")
    p, outs = run_route("pull_request")
    ok(p.returncode == 0 and outs.get("lean", "").split() == [f"proofs/{PID}.lean"], "a proof alone is checked once")
    # a statement without a proof yet: nothing added
    git(pr, "checkout", "-q", "-B", "noproof", "main~1")
    git(pr, "rm", "-q", f"proofs/{PID}.lean"); git(pr, "commit", "-q", "-m", "no proof")
    git(pr, "checkout", "-q", "-b", "s3")
    write(pr, f"Statements/{PID}.lean", STMT_NEW)
    git(pr, "add", "-A"); git(pr, "commit", "-q", "-m", "statement")
    git(pr, "checkout", "-q", "noproof"); git(pr, "merge", "-q", "--no-ff", "-m", "merge", "s3")
    p, outs = run_route("pull_request")
    ok(p.returncode == 0 and outs.get("lean", "").split() == [f"Statements/{PID}.lean"], "a statement with no proof yet: only itself")

# --- compile step: the verdict records the statement each accepted proof was compiled against
compile_step = step_script("check.yml", "Compile and audit")
with tempfile.TemporaryDirectory() as tmp:
    work, temp, bin_ = (os.path.join(tmp, x) for x in ("work", "temp", "bin"))
    for d in (work, temp, bin_):
        os.makedirs(d)
    write(work, f"Statements/{PID}.lean", STMT_OLD)
    write(work, f"proofs/{PID}.lean", PROOF)
    write(work, "targets.txt", f"proofs/{PID}.lean\n")
    # stand-ins: lake builds, tools/guard.py accepts (the real audit is tested in test_biology_guard*.py)
    write(bin_, "lake", "#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(bin_, "lake"), 0o755)
    write(work, "tools/guard.py", 'import json\nprint(json.dumps({"verdict": "accepted", "reason": "EXAMPLE", "log": ""}))\n')
    env = dict(os.environ, PATH=bin_ + os.pathsep + os.environ["PATH"], RUNNER_TEMP=temp, GITHUB_STEP_SUMMARY=os.path.join(temp, "summary"),
               EVENT="pull_request", HEAD_SHA="a" * 40)
    p = subprocess.run(["bash", "-c", compile_step], cwd=work, env=env, capture_output=True, text=True)
    ok(p.returncode == 0, "compile step runs" + ("" if p.returncode == 0 else f": {(p.stdout + p.stderr)[-400:]}"))
    v = json.load(open(os.path.join(work, "lean-verdict.json")))
    ok(v == {"head_sha": "a" * 40, "statements": {PID: hashlib.sha256(STMT_OLD.encode()).hexdigest()}},
       f"lean-verdict.json names the statement text checked (got {v})")
    # a rejected proof is not recorded
    write(work, "tools/guard.py", 'import json,sys\nprint(json.dumps({"verdict": "rejected", "reason": "EXAMPLE", "log": ""}))\nsys.exit(1)\n')
    os.remove(os.path.join(temp, "checked.txt"))
    p = subprocess.run(["bash", "-c", compile_step], cwd=work, env=env, capture_output=True, text=True)
    v = json.load(open(os.path.join(work, "lean-verdict.json")))
    ok(p.returncode == 1 and v["statements"] == {}, "a rejected proof is not recorded")

# --- automerge: the fragment that compares the checked statement with main's
am = open(os.path.join(ROOT, ".github", "workflows", "automerge.yml"), encoding="utf-8").read()
m = re.search(r"> stmt\.txt <<'PY'[^\n]*\n(.*?)\n\s*PY\n", am, re.S)
ok(m is not None, "automerge.yml compares the checked statement with main's")
frag = "\n".join(l[10:] if l.startswith(" " * 10) else l for l in m.group(1).splitlines()) + "\n"
ok(re.search(r'if \[ "\$KIND" = proof \]; then\s+# the statement text', am) is not None and "gh run download \"$RUN_ID\" --repo \"$REPO\" -n lean-verdict" in am,
   "automerge.yml reads the check's lean-verdict for a proof")
ok('t["statement"] = stmt' in am and "Statements" in am.split("sparse-checkout: |", 1)[1].split("- name:", 1)[0],
   "the ticket carries the fingerprint; main's Statements/ is checked out")
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, f"Statements/{PID}.lean", STMT_NEW)
    good = hashlib.sha256(STMT_NEW.encode()).hexdigest()

    def decide(verdict, sha="b" * 40):
        write(tmp, "lean/lean-verdict.json", json.dumps(verdict))
        return subprocess.run([sys.executable, "-I", "-", sha, PID], input=frag, cwd=tmp, capture_output=True, text=True)

    r = decide({"head_sha": "b" * 40, "statements": {PID: good}})
    ok(r.returncode == 0 and r.stdout.strip() == good, "checked against main's statement: handed on, with its fingerprint")
    r = decide({"head_sha": "b" * 40, "statements": {PID: hashlib.sha256(STMT_OLD.encode()).hexdigest()}})
    ok(r.returncode == 1, "checked against an older statement: left (re-run the check)")
    ok(decide({"head_sha": "c" * 40, "statements": {PID: good}}).returncode == 1, "a verdict for another head is not used")
    ok(decide({"head_sha": "b" * 40, "statements": {}}).returncode == 1, "no record for this proof: left")

print(f"\n{'FAILED' if FAIL else 'all passed'} ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
