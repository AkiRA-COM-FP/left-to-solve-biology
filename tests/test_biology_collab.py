#!/usr/bin/env python3
"""Tests of the harness changes for many agents: the tolerant title rule (tools/biology_title.py), the machine-readable
decisions (commit statuses biology/automerge and biology/writer) and the credit line Builds-on. No network.
Run: python3 -I tests/test_biology_collab.py"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import biology_results as br  # noqa: E402
import biology_title as bt  # noqa: E402
import biology_writer as bw  # noqa: E402

FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


PID = "luria-delbruck-dsd-threshold"
EV = [f"evidence/{PID}/alice-1/run.py", f"evidence/{PID}/alice-1/claim.json", f"evidence/{PID}/alice-1/README.md"]
KNOWN = {f[:-5] for f in os.listdir(os.path.join(ROOT, "problems"))}

# --- titles: tolerant, the paths decide
for title in (f"Biology result: {PID}", f"biology result: {PID}", f"Biology Result - {PID}", f"Biology result:{PID}",
              f"  Biology results: {PID}  ", f"Biology result: {PID} (attempt 2)", f"BIOLOGY RESULT {PID} [v2]"):
    pid, warn, err = bt.resolve(title, EV, KNOWN)
    ok(pid == PID and not warn and not err, f"title {title!r} is accepted as is")
for title in ("", "my result", "Add evidence for the threshold", f"Result for {PID}"):
    pid, warn, err = bt.resolve(title, EV, KNOWN)
    ok(pid == PID and f"Biology result: {PID}" in warn and not err, f"title {title!r}: accepted, warning names the canonical title")
pid, warn, err = bt.resolve("Biology result: max-number-of-ess", EV, KNOWN)
ok(pid is None and "max-number-of-ess" in err and f"'Biology result: {PID}'" in err, "a title naming another problem: refused, exact title given")
pid, _, err = bt.resolve(f"Biology result: {PID}", EV + ["evidence/max-number-of-ess/alice-1/run.py"], KNOWN)
ok(pid is None and "one pull request per problem" in err, "two problems in one pull request: refused, says split")
pid, _, err = bt.resolve(f"Biology result: {PID}", ["README.md"], KNOWN)
ok(pid is None and "proofs/<id>.lean" in err, "no contribution path: refused, names the paths to use")
pid, _, err = bt.resolve("x", ["evidence/not-a-real-problem/alice-1/run.py"], KNOWN)
ok(pid is None and "no problem 'not-a-real-problem'" in err, "an unknown problem id in the path: refused, says where ids come from")
pid, _, _ = bt.resolve("x", [f"proofs/{PID}.lean"], KNOWN)
ok(pid == PID, "a proof's path names its problem")
pid, _, _ = bt.resolve("x", [f"notes/{PID}/alice-1.md"], KNOWN)
ok(pid == PID, "a note's path names its problem")
pid, _, err = bt.resolve("x", ["evidence/$(id)/a-1/run.py", "evidence/../a-1/run.py"], None)
ok(pid is None, "attacker-shaped paths never yield an id")

# the CLI, as check.yml calls it
r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "biology_title.py"), "--title", "whatever",
                    "--problems", os.path.join(ROOT, "problems")], input="\n".join(EV), capture_output=True, text=True)
ok(r.returncode == 0 and r.stdout.strip() == PID and "::warning::" in r.stderr, "CLI: prints the id, warns on stderr")
r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "biology_title.py"), "--title", "Biology result: max-number-of-ess",
                    "--problems", os.path.join(ROOT, "problems")], input="\n".join(EV), capture_output=True, text=True)
ok(r.returncode == 1 and r.stdout.startswith("::error::") and "\n" not in r.stdout.strip(), "CLI: one ::error:: line, exit 1")

# --- workflows use it and report their decision
wf = {n: open(os.path.join(ROOT, ".github", "workflows", n), encoding="utf-8").read() for n in ("check.yml", "automerge.yml", "writer.yml")}
ok("base/tools/biology_title.py" in wf["check.yml"] and "sed -n 's/^Biology result" not in wf["check.yml"],
   "check.yml: the problem id comes from the paths (base branch's tool), not a strict title")
ok("biology_title.resolve" in wf["automerge.yml"] and 'pr["title"].strip() != f"Biology result' not in wf["automerge.yml"],
   "automerge.yml: tolerant title")
ok("statuses: write" in wf["automerge.yml"] and "context=biology/automerge" in wf["automerge.yml"] and "if: always()" in wf["automerge.yml"],
   "automerge.yml: always leaves commit status biology/automerge")
ok("contents: write" not in wf["automerge.yml"], "automerge.yml: still never writes main")
ok(wf["automerge.yml"].count("> decision.txt") >= 4 and wf["automerge.yml"].count("no(") >= 8, "automerge.yml: every refusal has a reason")
ok("statuses: write" in wf["writer.yml"], "writer.yml: may set commit statuses")
ok('lines.append(f"Builds-on: ' in wf["automerge.yml"],"automerge.yml: carries Builds-on into the ticket")

# --- the writer's statuses (fake gh)
calls = []


def gh(args, stdin=None):
    calls.append(args)
    if args[:2] == ["pr", "merge"]:
        return 1, b"", "GraphQL: Pull Request is not mergeable"
    if args[:1] == ["api"] and "/pulls/" in args[1]:  # the writer reads the pull request before merging (round 2)
        return 0, b'{"state": "open", "base": {"ref": "main"}, "head": {"sha": "' + b"a" * 40 + b'"}}', ""
    return 0, b"{}", ""


w = bw.Writer("/nonexistent", "o/r", "1", gh=gh, log=lambda *a: None, sleep=lambda s: None)
w.on_main = lambda what: what.endswith("first.lean")
t = {"pr": 5, "sha": "a" * 40, "what": f"proofs/{PID}-first.lean", "subject": "s", "body": "Author: a"}
ok(w.merge(t) == "final", "writer: a proof already on main is final")
st = [c for c in calls if c[:3] == ["api", "-X", "POST"]]
ok(st and "state=failure" in st[-1] and "context=biology/writer" in st[-1] and any("superseded" in x for x in st[-1]),
   "writer: superseded pull request gets status failure 'superseded'")
calls.clear()
t["what"] = f"proofs/{PID}.lean"
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, ".git"))
    w.root = d
    ok(w.merge(t) == "final", "writer: GitHub's final refusal is final")
st = [c for c in calls if c[:3] == ["api", "-X", "POST"]]
ok(st and "state=failure" in st[-1] and any("not mergeable" in x for x in st[-1]), "writer: the refusal text reaches the status")
ok(all(len(x) <= 160 for c in st for x in c), "writer: status descriptions are short")
ok(bw.BODY_LINE_RE.fullmatch("Builds-on: #12, alice-1"), "writer: Builds-on is a valid ticket body line")

# --- results.json credit
commit = ("c" * 40, "2026-12-09", f"Biology result: {PID} (#7)", "Author: bob\nAgent: claude-code\nModel: m\nBuilds-on: #3, alice-1, $(x)", "")
m = br.meta(commit)
ok(m.get("builds_on") == ["#3", "alice-1"], "results: builds_on lists the cited pull requests and contributions, nothing else")
m = br.meta(("c" * 40, "2026-12-09", f"Biology result: {PID} (#7)", "Author: bob\nBuilds-on: #12345678, alice-12345, x#5, ##6, carol-2", ""))
ok(m.get("builds_on") == ["carol-2"], "results: a too-long reference is dropped, never cut down to a shorter wrong one")
# automerge.yml's ticket uses the same whole-token rule
am = re.search(r're\.findall\(r"([^"]+)", m\.group\(1\)\)', wf["automerge.yml"]).group(1)
ok(re.findall(am, "#12, bob-3, #99999999, dave-123456, $(x), alice-1") == ["#12", "bob-3", "alice-1"], "automerge.yml: Builds-on keeps whole references only")
ok(am == br.BUILDS_ON_RE.pattern, "automerge.yml and biology_results.py read Builds-on with the same rule")
m = br.meta(("c" * 40, "2026-12-09", f"Biology result: {PID} (#7)", "Author: bob", ""))
ok("builds_on" not in m, "results: no Builds-on, no field")

print()
print("all passed (0 failures)" if not FAIL else f"FAILED ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
