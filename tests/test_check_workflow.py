#!/usr/bin/env python3
"""check.yml's check job (it compiles a pull request's Lean files) works on the base branch's tree plus only the Lean
files to check: a file the pull request adds elsewhere (a root lakefile.lean, which Lake runs as Lean code before
lakefile.toml; a module under tools/) is not there when Lake and tools/guard.py run. Runs the job's "Files to check"
step, taken from the workflow file, on a throwaway git repository. No network. Run: python3 -I tests/test_check_workflow.py"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WF = os.path.join(HERE, "..", ".github", "workflows", "check.yml")
FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


def step_script(name):
    lines = open(WF, encoding="utf-8").read().splitlines()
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
    subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


def write(root, path, text):
    os.makedirs(os.path.dirname(os.path.join(root, path)) or root, exist_ok=True)
    with open(os.path.join(root, path), "w", encoding="utf-8") as f:
        f.write(text)


script = step_script("Files to check")
with tempfile.TemporaryDirectory() as tmp:
    root, temp = os.path.join(tmp, "repo"), os.path.join(tmp, "runner-temp")
    os.makedirs(root); os.makedirs(temp)
    git(root, "init", "-q", "-b", "main")
    write(root, "lakefile.toml", "name = \"base\"\n")
    write(root, "tools/guard.py", "# base guard\n")
    write(root, "Statements/example-one.lean", "-- base statement\n")
    git(root, "add", "-A"); git(root, "commit", "-q", "-m", "base")
    git(root, "checkout", "-q", "-b", "pr")
    write(root, "proofs/example-one.lean", "-- the proof\n")
    write(root, "lakefile.lean", "-- Lean code Lake would run\n")
    write(root, "tools/json.py", "# planted module\n")
    write(root, "tools/guard.py", "# changed guard\n")
    git(root, "add", "-A"); git(root, "commit", "-q", "-m", "pr")
    # GitHub's merge commit: HEAD^1 is the base
    git(root, "checkout", "-q", "main"); git(root, "merge", "-q", "--no-ff", "-m", "merge", "pr")
    env = dict(os.environ, EVENT="pull_request", LEAN="proofs/example-one.lean", RUNNER_TEMP=temp)
    p = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True)
    ok(p.returncode == 0, "the step runs" + ("" if p.returncode == 0 else f": {p.stderr.strip()[:300]}"))
    ok(not os.path.exists(os.path.join(root, "lakefile.lean")), "a lakefile.lean the pull request adds is gone")
    ok(not os.path.exists(os.path.join(root, "tools", "json.py")), "a file the pull request adds under tools/ is gone")
    ok(open(os.path.join(root, "tools", "guard.py")).read() == "# base guard\n", "tools/guard.py is the base branch's")
    ok(open(os.path.join(root, "proofs", "example-one.lean")).read() == "-- the proof\n", "the proof to check is the pull request's")
    ok(open(os.path.join(root, "targets.txt")).read().split() == ["proofs/example-one.lean"], "targets.txt lists the file to check")
    with open(os.path.join(root, "targets.txt"), encoding="utf-8") as f:
        seen = sum(1 for _ in f)
    ok(seen == 1, "the one file to check ends with a newline (a shell `read` loop sees it)")
    # the compile step's loop, on a list of two (a statement and its proof): both are audited
    env["LEAN"] = "Statements/example-one.lean proofs/example-one.lean"
    git(root, "checkout", "-q", "-f", "main"); git(root, "clean", "-ffdxq")  # back on the merge commit
    p = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True)
    loop = step_script("Compile and audit").split("\n")
    body = "\n".join(l for l in loop if l.startswith("while ") or l.startswith("  N=") or l.startswith("done ")
                     or l.startswith("FAIL=0"))
    probe = body.replace("while IFS= read -r F || [ -n \"$F\" ]; do", "while IFS= read -r F || [ -n \"$F\" ]; do echo \"$F\"")
    q = subprocess.run(["bash", "-c", probe], cwd=root, capture_output=True, text=True)
    ok(p.returncode == 0 and q.stdout.split() == ["Statements/example-one.lean", "proofs/example-one.lean"],
       "the compile step's loop reads every file to check" + ("" if q.returncode == 0 else f": {q.stderr.strip()[:200]}"))
    env["LEAN"] = "proofs/../lakefile.lean"
    git(root, "checkout", "-q", "-f", "main"); git(root, "clean", "-ffdxq")
    p = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True)
    ok(p.returncode != 0, "a path outside proofs/ and Statements/ is refused")

print(f"\n{'FAILED' if FAIL else 'all passed'} ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
