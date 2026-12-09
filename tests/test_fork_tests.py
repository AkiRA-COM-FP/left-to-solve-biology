#!/usr/bin/env python3
"""check.yml's tests job never runs a fork's own tools/ or tests/: on a fork's pull request the base branch's checkers
and tests check its files (round 4). Runs the job's step, taken from the workflow file, on a throwaway repository whose
"pull request" changes a test and adds a test and a module that would leave a marker if run. No network.
Run: python3 -I tests/test_fork_tests.py. Everything here is a clearly marked EXAMPLE."""
import os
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


wf = open(WF, encoding="utf-8").read()
tests_job = wf.split("\n  tests:\n", 1)[1]
ok("fetch-depth: 2" in tests_job.split("- name:", 1)[0], "the tests job fetches the base (HEAD^1 of the merge)")
ok("github.event.pull_request.head.repo.full_name != github.repository" in tests_job, "a fork is told apart from a branch of this repository")

script = step_script("Problem files and tests")
for from_fork in (True, False):
    with tempfile.TemporaryDirectory() as tmp:
        root, marker = os.path.join(tmp, "repo"), os.path.join(tmp, "MARKER")
        os.makedirs(root)
        git(root, "init", "-q", "-b", "main")
        write(root, "problems/example-p.json", "{}\n")
        write(root, "tools/biology_check.py", "import sys\nsys.exit(0)\n")
        write(root, "tests/test_example.py", "print('EXAMPLE base test')\n")
        write(root, "tests/test_example.sh", "echo EXAMPLE base shell test\n")
        git(root, "add", "-A"); git(root, "commit", "-q", "-m", "base")
        git(root, "checkout", "-q", "-b", "pr")
        leave = f"open({marker!r}, 'a').write('ran\\n')\n"
        write(root, "tests/test_example.py", "# EXAMPLE changed test\n" + leave)
        write(root, "tests/test_added.py", "# EXAMPLE added test\n" + leave)
        write(root, "tests/test_added.sh", f"echo ran >> {marker}\n")
        write(root, "tools/biology_check.py", "# EXAMPLE changed checker\n" + leave)
        write(root, "problems/example-q.json", "{}\n")
        git(root, "add", "-A"); git(root, "commit", "-q", "-m", "pr")
        git(root, "checkout", "-q", "main"); git(root, "merge", "-q", "--no-ff", "-m", "merge", "pr")  # HEAD^1 is the base
        env = dict(os.environ, EVENT="pull_request", FROM_FORK="true" if from_fork else "false")
        p = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True)
        ok(p.returncode == 0, f"the step runs (fork={from_fork})" + ("" if p.returncode == 0 else f": {(p.stdout + p.stderr)[-300:]}"))
        if from_fork:
            ok(not os.path.exists(marker), "fork: none of its own tests or tools ran")
            ok("EXAMPLE base test" in p.stdout and "EXAMPLE base shell test" in p.stdout, "fork: the base branch's tests ran")
            ok(not os.path.exists(os.path.join(root, "tests", "test_added.py")), "fork: a test it adds is gone")
            ok(os.path.exists(os.path.join(root, "problems", "example-q.json")), "fork: its other files stay, to be checked")
        else:
            ok(os.path.exists(marker), "a branch of this repository (write access): its own tests run, as before")

print(f"\n{'FAILED' if FAIL else 'all passed'} ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
