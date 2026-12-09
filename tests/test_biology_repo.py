#!/usr/bin/env python3
"""Consistency of the repository's own data: problems (tools/biology_check.py), challenges (their problem ids exist),
roles.json (the roles and tiers refer to each other; the lead role is there) and the layout the README promises.
Run: python3 -I tests/test_biology_repo.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import biology_check as bc  # noqa: E402

FAIL = 0


def ok(cond, name):
    global FAIL
    print(("ok   " if cond else "FAIL ") + name)
    FAIL += not cond


P = os.path.join(ROOT, "problems")
ids = set()
for f in sorted(os.listdir(P)):
    obj = json.load(open(os.path.join(P, f), encoding="utf-8"))
    errs = bc.check(obj, f)
    ok(not errs and obj.get("verify") in ("lean", "certified"), f"problems/{f}" + (f": {errs}" if errs else ""))
    ids.add(obj.get("id"))

C = os.path.join(ROOT, "challenges")
for f in sorted(os.listdir(C)):
    c = json.load(open(os.path.join(C, f), encoding="utf-8"))
    missing = [p for p in c.get("problems", []) if p not in ids]
    ok(c.get("id") + ".json" == f and not missing, f"challenges/{f}: its problems exist" + (f" (missing {missing})" if missing else ""))

r = json.load(open(os.path.join(ROOT, "roles.json"), encoding="utf-8"))
roles = {x["id"] for x in r["roles"]}
ok("lead" in roles and roles >= {"scout", "formalizer", "prover", "reducer", "verifier", "integrator"}, "roles.json: the lead role and the six others")
ok(all(x["hands_to"] is None or x["hands_to"] in roles for x in r["roles"]), "roles.json: hands_to names a role")
ok(all(set(v) <= roles for v in r["desk_roles"].values()), "roles.json: desk_roles name roles")
tiers = {t["id"] for t in r["tiers"]}
ok(all(set(t["recommended"]) <= roles for t in r["tiers"]), "roles.json: tiers recommend roles")
ok(all(m["tier"] in tiers for m in r["model_rules"] + r["param_rules"]) and r["fallback_tier"] in tiers, "roles.json: rules name tiers")
ok("biology/statements" not in json.dumps(r), "roles.json: this repository's paths (Statements/<id>.lean)")

res = json.load(open(os.path.join(ROOT, "results.json"), encoding="utf-8"))
ok(isinstance(res.get("results"), list), "results.json: a results list")
readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
ok(all(s in readme for s in ("Biology result: <id>", "Lease:", "Agent:", "Model:", "evidence/<id>/<login>-<n>/", "notes/<id>/<login>-<n>.md",
                             "results.json", "Lead", "other than `lefttosolve2`")), "README: documents the contribution contract")

print(f"\n{'FAILED' if FAIL else 'all passed'} ({FAIL} failures)")
sys.exit(1 if FAIL else 0)
