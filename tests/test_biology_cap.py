#!/usr/bin/env python3
"""The per-author cap reads every page of the author's open items (tools/biology_cap.py and check.yml's cap step, run
with a fake gh and git): 100 older open issues no longer push the pull requests out of the listing. No network; writes
only in a temp dir. Run: python3 -I tests/test_biology_cap.py"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import biology_cap as cap  # noqa: E402

FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


def issue(n):
    return {"number": n, "user": {"login": "mallory"}}


def pull(n):
    return dict(issue(n), pull_request={"url": "x"})


# mallory: 100 issues first, then 11 pull requests (#101..#111); #112 is the one being checked
ITEMS = [issue(n) for n in range(1, 101)] + [pull(n) for n in range(101, 112)]
PAGES = [ITEMS[i:i + 100] for i in range(0, len(ITEMS), 100)]

ok(cap.read_arrays(json.dumps(ITEMS)) == ITEMS, "read_arrays: one array")
ok(cap.read_arrays("".join(json.dumps(p) + "\n" for p in PAGES)) == ITEMS, "read_arrays: concatenated pages")
for bad in ('{"message": "rate limit"}', "[1] {}", "[1"):
    try:
        cap.read_arrays(bad)
        ok(False, f"read_arrays refuses {bad!r}")
    except ValueError:
        ok(True, f"read_arrays refuses {bad!r}")
ok(cap.over_cap(PAGES[0], "mallory", 112) == [], "the first page alone (the old listing) misses the pull requests")
ok(len(cap.over_cap(ITEMS, "mallory", 112)) == 11, "every page: 11 older pull requests, over the cap")


def cli(stdin, *extra):
    return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "biology_cap.py"), "--author", "mallory",
                           "--pr", "112", *extra], input=stdin, capture_output=True, text=True)


r = cli("".join(json.dumps(p) for p in PAGES))
ok(r.returncode == 1 and "11 older open pull requests" in r.stdout, "CLI: concatenated pages, over the cap")
r = cli("[]", "--truncated")
ok(r.returncode == 1 and "more than" in r.stdout, "CLI: --truncated is over the cap")
r = cli('{"message": "API rate limit exceeded"}')
ok(r.returncode == 2, "CLI: unreadable listing, not enforced (exit 2)")

# --- check.yml's cap step, with a fake gh serving pages and a fake git giving the base branch's tool
wf = open(os.path.join(ROOT, ".github", "workflows", "check.yml"), encoding="utf-8").read()
m = re.search(r"- name: Per-author cap.*?\n        run: \|\n(.*?)\n      - name:", wf, re.S)
ok(m is not None, "check.yml: the cap step is found")
script = "\n".join(l[10:] for l in m.group(1).splitlines())


def run_step(pages, fail_page=None):
    with tempfile.TemporaryDirectory() as d:
        b = os.path.join(d, "bin")
        os.makedirs(b)
        for i, p in enumerate(pages, 1):
            json.dump(p, open(os.path.join(d, f"page{i}.json"), "w"))
        open(os.path.join(b, "gh"), "w").write(
            "#!/bin/sh\n" + f'echo "$2" >> "{d}/gh.log"\n'
            + 'P=$(printf "%s" "$2" | sed -n "s/.*[?&]page=\\([0-9]*\\).*/\\1/p")\n'
            + (f'[ "$P" = {fail_page} ] && exit 1\n' if fail_page else "")
            + f'[ -f "{d}/page$P.json" ] && cat "{d}/page$P.json" || echo "[]"\n')
        open(os.path.join(b, "git"), "w").write(f'#!/bin/sh\ncat "{os.path.join(ROOT, "tools", "biology_cap.py")}"\n')
        for f in ("gh", "git"):
            os.chmod(os.path.join(b, f), 0o755)
        env = {"PATH": b + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"), "REPO": "o/r", "AUTHOR": "mallory",
               "PR": "112", "HOME": d}
        r = subprocess.run(["bash", "-c", script], cwd=d, env=env, capture_output=True, text=True)
        calls = open(os.path.join(d, "gh.log")).read().split() if os.path.exists(os.path.join(d, "gh.log")) else []
        return r, calls


r, calls = run_step(PAGES)
ok(r.returncode == 1 and "over the per-author cap" in r.stdout, "step: 100 issues then 11 pull requests: over the cap")
ok(len(calls) == 2 and all("per_page=100" in c for c in calls), "step: reads page 2, stops at the short page")
r, calls = run_step([[pull(n) for n in range(101, 105)]])
ok(r.returncode == 0 and len(calls) == 1, "step: 4 open pull requests, one page, within the cap")
full = [[issue(n) for n in range(i * 100 + 1, i * 100 + 101)] for i in range(10)]
r, calls = run_step(full)
ok(r.returncode == 1 and len(calls) == 10 and "more than" in r.stdout, "step: 10 full pages: stops reading, over the cap")
r, calls = run_step(PAGES, fail_page=2)
ok(r.returncode == 0 and "not enforced" in r.stdout, "step: GitHub fails: cap not enforced, nobody blocked")

print()
print("all passed (0 failures)" if not FAIL else f"FAILED ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
