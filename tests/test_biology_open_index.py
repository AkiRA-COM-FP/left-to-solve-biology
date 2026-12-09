#!/usr/bin/env python3
"""Tests of tools/biology_open_index.py (open pull requests per problem, published to the branch desk-index for the
site's desk), with a fake `gh` and local git remotes. No network.
Run: python3 -I tests/test_biology_open_index.py
Every pull request, login and problem here is a clearly marked EXAMPLE."""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import biology_open_index as oi  # noqa: E402

FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


KNOWN = {"example-p", "example-p-two", "example-q"}
NOW = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)
ROWS = [
    [12, "Biology result: example-p", "alice", "2026-12-09T10:00:00Z", "oma/biology-example-p-alice-1"],
    [13, "biology result - EXAMPLE-P (attempt 2)", "bob", "2026-12-09T10:05:00Z", "patch-1"],       # by hand, tolerant title
    [14, "my work", "carol", "2026-12-09T10:06:00Z", "oma/biology-example-p-two-carol-3"],           # by branch: the longest id
    [15, "Biology result: example-unknown", "dave", "2026-12-09T10:07:00Z", "x"],                     # not a problem: left out
    [16, "Fix README", "erin", "2026-12-09T10:08:00Z", "readme"],                                      # not a contribution
    [17, "Biology result: example-q", "bad login!", "2026-12-09T10:09:00Z", "x"],                     # login not a login
    [18, "Biology result: example-q", "frank", "<script>", "x"],                                      # bad date: kept, at null
    ["19", "Biology result: example-q", "gina", "2026-12-09T10:10:00Z", "x"],                         # not a number
]

ok(oi.problem_of("Biology result: example-p", "", KNOWN) == "example-p", "title")
ok(oi.problem_of("BIOLOGY RESULTS: example-q", "", KNOWN) == "example-q", "title, any case")
ok(oi.problem_of("WIP", "oma/biology-example-p-two-carol-3", KNOWN) == "example-p-two", "branch: the longest known id")
ok(oi.problem_of("WIP", "oma/biology-example-p-alice-1", KNOWN) == "example-p", "branch")
ok(oi.problem_of("WIP", "oma/biology-nope-alice-1", KNOWN) is None, "branch of an unknown problem")
ok(oi.problem_of("Biology result: ../../etc", "", KNOWN) is None, "nothing but a known id comes out")

d = oi.build(ROWS, KNOWN, "example-owner/example-bio", NOW)
ok(d["version"] == 1 and d["generated_at"] == "2026-12-09T12:00:00Z" and d["repo"] == "example-owner/example-bio", "header")
ok(d["open"] == {
    "example-p": [{"pr": 12, "by": "alice", "at": "2026-12-09T10:00:00Z"}, {"pr": 13, "by": "bob", "at": "2026-12-09T10:05:00Z"}],
    "example-p-two": [{"pr": 14, "by": "carol", "at": "2026-12-09T10:06:00Z"}],
    "example-q": [{"pr": 18, "by": "frank", "at": None}],
}, f"open pull requests per problem, whitelisted ({d['open']})")
many = [[n, "Biology result: example-p", f"user{n}", "2026-12-09T10:00:00Z", "x"] for n in range(100, 140)]
ok(len(oi.build(many, KNOWN, "o/r", NOW)["open"]["example-p"]) == oi.PER_PROBLEM, "at most PER_PROBLEM per problem")
# one account cannot make every problem look taken (junk pull requests): one entry per author and problem, and only the
# author's PER_AUTHOR oldest open pull requests count
same = [[n, "Biology result: example-p", "mallory" if n % 2 else "Mallory", "2026-12-09T10:00:00Z", "x"] for n in range(100, 140)]
ok(oi.build(same, KNOWN, "o/r", NOW)["open"]["example-p"] == [{"pr": 100, "by": "Mallory", "at": "2026-12-09T10:00:00Z"}],
   "one author's many pull requests on one problem count once (the oldest), whatever the login's case")
ids = [f"example-z{i:02d}" for i in range(30)]
spam = [[200 + i, f"Biology result: {pid}", "mallory", "2026-12-09T10:00:00Z", "x"] for i, pid in reversed(list(enumerate(ids)))]
o = oi.build(spam, KNOWN | set(ids), "o/r", NOW)["open"]
ok(sorted(o) == ids[:oi.PER_AUTHOR] and oi.PER_AUTHOR == 10, "one author counts on at most PER_AUTHOR problems: the oldest pull requests")
ok(oi.due(None, d, NOW) and not oi.due(d, d, NOW + dt.timedelta(minutes=5)) and oi.due(d, d, NOW + dt.timedelta(minutes=61))
   and oi.due(d, dict(d, open={}), NOW), "pushed when changed, or once an hour")

# end to end: a fake gh, the repository as a local bare remote; main must not change
T = tempfile.mkdtemp()
try:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    run = lambda *a, **k: subprocess.run(a, check=True, capture_output=True, text=True, env=env, **k)
    run("git", "init", "-q", "--bare", "-b", "main", f"{T}/remote.git")
    run("git", "init", "-q", "-b", "main", f"{T}/src")
    os.makedirs(f"{T}/src/problems")
    for pid in KNOWN:
        open(f"{T}/src/problems/{pid}.json", "w").write('{"id": "%s", "title": "EXAMPLE"}\n' % pid)
    run("git", "-C", f"{T}/src", "add", "-A"); run("git", "-C", f"{T}/src", "commit", "-qm", "EXAMPLE main")
    run("git", "-C", f"{T}/src", "push", "-q", f"{T}/remote.git", "HEAD:main")
    run("git", "clone", "-q", f"{T}/remote.git", f"{T}/work")
    main0 = run("git", "--git-dir", f"{T}/remote.git", "rev-parse", "main").stdout.strip()
    os.makedirs(f"{T}/bin")
    with open(f"{T}/bin/gh", "w") as f:
        f.write('#!/bin/sh\necho "$*" >> "$GH_LOG"\ncat "$GH_ROWS"\n')
    os.chmod(f"{T}/bin/gh", 0o755)
    with open(f"{T}/rows.jsonl", "w") as f:
        f.write("\n".join(json.dumps(r) for r in ROWS) + "\nnot json\n")
    cli = dict(env, PATH=f"{T}/bin:{env['PATH']}", GH_LOG=f"{T}/gh.log", GH_ROWS=f"{T}/rows.jsonl", REPO="example-owner/example-bio")
    tool = os.path.join(ROOT, "tools", "biology_open_index.py")
    r = subprocess.run([sys.executable, "-I", tool, "--root", f"{T}/work", "--publish"], capture_output=True, text=True, env=cli)
    ok(r.returncode == 0 and "published" in r.stdout and "4 open pull request(s) on 3 problem(s)" in r.stdout, f"publishes ({r.stdout}{r.stderr})")
    ok("api --paginate repos/example-owner/example-bio/pulls?state=open&per_page=100" in open(f"{T}/gh.log").read(), "lists open pull requests through gh's API")
    files = run("git", "--git-dir", f"{T}/remote.git", "ls-tree", "--name-only", "desk-index").stdout.split()
    pub = json.loads(run("git", "--git-dir", f"{T}/remote.git", "show", "desk-index:open-prs.json").stdout)
    ok(files == ["open-prs.json"] and pub["open"]["example-p"][1]["pr"] == 13, "desk-index holds one file: open-prs.json")
    ok(run("git", "--git-dir", f"{T}/remote.git", "rev-parse", "main").stdout.strip() == main0, "main is untouched")
    ok(run("git", "--git-dir", f"{T}/remote.git", "rev-list", "--count", "desk-index").stdout.strip() == "1", "one commit, no history kept")
    r2 = subprocess.run([sys.executable, "-I", tool, "--root", f"{T}/work", "--publish"], capture_output=True, text=True, env=cli)
    ok(r2.returncode == 0 and "unchanged" in r2.stdout, f"unchanged: nothing pushed ({r2.stdout}{r2.stderr})")
    with open(f"{T}/rows.jsonl", "w") as f:
        f.write(json.dumps(ROWS[0]) + "\n")
    r3 = subprocess.run([sys.executable, "-I", tool, "--root", f"{T}/work", "--publish"], capture_output=True, text=True, env=cli)
    pub = json.loads(run("git", "--git-dir", f"{T}/remote.git", "show", "desk-index:open-prs.json").stdout)
    ok(r3.returncode == 0 and list(pub["open"]) == ["example-p"] and len(pub["open"]["example-p"]) == 1, "a closed pull request drops off")
    r4 = subprocess.run([sys.executable, "-I", tool, "--root", f"{T}/work", "--publish", "--branch", "main"], capture_output=True, text=True, env=cli)
    ok(r4.returncode != 0 and "refusing" in (r4.stderr + r4.stdout)
       and run("git", "--git-dir", f"{T}/remote.git", "rev-parse", "main").stdout.strip() == main0, "refuses to publish to main")
    r5 = subprocess.run([sys.executable, "-I", tool, "--root", f"{T}/work"], capture_output=True, text=True, env=dict(cli, REPO="bad repo"))
    ok(r5.returncode != 0, "REPO must be owner/name")
finally:
    shutil.rmtree(T, ignore_errors=True)

print("all passed" if not FAIL else f"{FAIL} failed")
sys.exit(1 if FAIL else 0)
