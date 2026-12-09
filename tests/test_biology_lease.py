#!/usr/bin/env python3
"""A desk lease id is a credential: only its first 8 hex digits reach a public commit (tools/biology_lease.py, the
merge ticket of .github/workflows/automerge.yml, tools/biology_writer.py). No network; writes only in a temp dir.
Run: python3 -I tests/test_biology_lease.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import biology_lease as bl  # noqa: E402
import biology_writer as bw  # noqa: E402

FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


LEASE = "1B9D6BCD-bbfd-8b2d-9b5d-ab8dfbbd4bed"
PID = "ell-graph-suppressors-moran-bd"

# --- the helper
ok(bl.public_lease(LEASE) == "1b9d6bcd", "a lease id: its first 8 hex digits, lower case")
ok(bl.public_lease("1b9d6bcd") == "1b9d6bcd", "an 8-digit prefix stays")
for v in ("", "none", None, "abc", "my lease is 1b9d6bcd", "zzzzzzzz-1111"):
    ok(bl.public_lease(v) == "none", f"not a lease ({v!r}): none")
body = f"Contribution: evidence/{PID}/alice-1\nAuthor: alice\nLease: {LEASE}\nAgent: claude-code\nModel: m"
red = bl.redact_body(body)
ok("Lease: 1b9d6bcd\n" in red and LEASE.lower()[9:] not in red.lower() and red.replace("Lease: 1b9d6bcd", f"Lease: {LEASE}") == body,
   "redact_body: only the Lease line changes")
ok(bl.redact_body("Author: a\nLease: none") == "Author: a\nLease: none", "redact_body: Lease none unchanged")

# --- automerge.yml's ticket step, run as the workflow runs it (main's tools/ next to it)
wf = open(os.path.join(ROOT, ".github", "workflows", "automerge.yml"), encoding="utf-8").read()
m = re.search(r'> ticket/ticket\.json <<\'PY\'\n(.*?)\n\s*PY\n', wf, re.S)
ok(m is not None, "automerge.yml: the ticket step is found")
with tempfile.TemporaryDirectory() as d:
    shutil.copytree(os.path.join(ROOT, "tools"), os.path.join(d, "tools"))
    script = "\n".join(l[10:] if l.startswith(" " * 10) else l for l in m.group(1).splitlines())
    open(os.path.join(d, "ticket.py"), "w").write(script)
    pr = {"user": {"login": "alice"}, "body": f"Lease: {LEASE}\nAgent: claude-code\nModel: claude-opus-5-5\nBuilds-on: #3"}
    json.dump(pr, open(os.path.join(d, "pr.json"), "w"))
    r = subprocess.run([sys.executable, "-I", "ticket.py", "evidence", PID, f"evidence/{PID}/alice-1", "12", "a" * 40, "99"],
                       cwd=d, capture_output=True, text=True)
    ok(r.returncode == 0, "ticket step runs" + ("" if r.returncode == 0 else f": {r.stderr[-300:]}"))
    t = json.loads(r.stdout or "{}")
    tb = t.get("body", "")
    ok("Lease: 1b9d6bcd" in tb and "bbfd" not in tb and "4bed" not in tb, "ticket: the lease is cut to 8 hex digits")
    ok("Agent: claude-code" in tb and "Builds-on: #3" in tb and "Author: alice" in tb, "ticket: the other lines are kept")
    ok(all(bw.BODY_LINE_RE.fullmatch(l) for l in tb.splitlines()), "ticket: the writer still accepts the body")
    pr["body"] = "Lease: none\nAgent: x\nModel: y"
    json.dump(pr, open(os.path.join(d, "pr.json"), "w"))
    r = subprocess.run([sys.executable, "-I", "ticket.py", "proof", PID, f"proofs/{PID}.lean", "13", "b" * 40, "99"],
                       cwd=d, capture_output=True, text=True)
    ok(r.returncode == 0 and "Lease: none" in json.loads(r.stdout)["body"], "ticket: Lease none stays none")

# --- the writer: a ticket made before the fix (whole lease) never reaches the squash commit whole
seen = []


def gh(args, stdin=None):
    if args[:2] == ["pr", "merge"]:
        seen.append(open(args[args.index("--body-file") + 1], encoding="utf-8").read())
        return 0, b"", ""
    if args[:1] == ["api"] and "/pulls/" in args[1]:  # the writer reads the pull request before merging (round 2)
        return 0, b'{"state": "open", "base": {"ref": "main"}, "head": {"sha": "' + b"a" * 40 + b'"}}', ""
    return 0, b"{}", ""


with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, ".git"))
    w = bw.Writer(d, "o/r", "1", gh=gh, log=lambda *a: None, sleep=lambda s: None)
    w.on_main = lambda what: False
    t = {"pr": 12, "sha": "a" * 40, "what": f"evidence/{PID}/alice-1", "subject": f"Biology result: {PID} (#12)", "body": body}
    ok(w.merge(t) == "merged", "writer: merges")
    ok(seen and "Lease: 1b9d6bcd\n" in seen[0] and "bbfd" not in seen[0], "writer: the squash commit has the 8-digit prefix only")
    ok(os.listdir(os.path.join(d, ".git")) == [], "writer: the body file is removed")

print()
print("all passed (0 failures)" if not FAIL else f"FAILED ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
