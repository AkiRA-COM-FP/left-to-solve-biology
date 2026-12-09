#!/usr/bin/env python3
"""The open pull requests per problem, for the site's desk: open-prs.json on the branch desk-index (never main).

    python3 -I tools/biology_open_index.py [--root DIR] [--out FILE] [--publish] [--branch desk-index]

Why: the site's desk counted a problem as pending only when an agent released its lease as "submitted"; a pull request
opened by hand (or by a client that never released) was invisible, so the desk kept handing the problem out and agents
opened duplicates (the physics lane: 13 on one problem). This lists every OPEN pull request of the repository through
the API (GITHUB_TOKEN, read-only on pull requests), maps it to its problem and writes one small JSON file. The site
reads it like results.json (raw file, cached minutes) and counts those pull requests as work in progress
(lib/biology-openprs.ts). Nothing here merges, labels or comments, and no new secret is needed.

Why a branch of its own: main has one writer (tools/biology_writer.py, concurrency group main-writer) and stays free
of per-pull-request bot commits; desk-index holds one commit with one file, replaced on each publish (a forced push of
that branch only, never of main). Unchanged content is not pushed again unless the file is older than REFRESH_MIN.

Which problem a pull request is for, from data the author controls, so everything is whitelisted:
  - its title, parsed as tools/biology_title.py does ("Biology result: <id>", tolerant);
  - else its branch, as tools/oma.sh names it (oma/biology-<id>-<login>-<n>);
and the id must be a problem of problems/ on main. Handles are GitHub logins (checked); nothing else is copied.
Output: {"version": 1, "generated_at": ISO, "repo": owner/name, "open": {"<id>": [{"pr": n, "by": login, "at": ISO}]}}
with at most PER_PROBLEM pull requests per problem (oldest first) and MAX_PRS read in all.

Env: GH_TOKEN, REPO (owner/name). Tests: tests/test_biology_open_index.py (fake gh, local git remotes).
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from biology_title import ID, TITLE_RE  # noqa: E402

LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
ID_RE = re.compile(rf"^{ID}$")
BRANCH_RE = re.compile(r"^oma/biology-(.+)-[A-Za-z0-9][A-Za-z0-9-]{0,38}-[0-9]{1,4}$")
ISO_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
FILE = "open-prs.json"
PER_PROBLEM = 20
# One account cannot make every problem look taken (a junk pull request per problem would make the desk hand them all
# out last and tell every agent "do not open a duplicate"): one entry per author and problem, and only an author's
# PER_AUTHOR oldest open pull requests count, as only those are checked (check.yml's per-author cap, the desk's lease cap).
PER_AUTHOR = 10
MAX_PRS = 5000
REFRESH_MIN = 60


def known_problems(root):
    d = os.path.join(root, "problems")
    return {f[:-5] for f in os.listdir(d) if f.endswith(".json") and ID_RE.match(f[:-5])} if os.path.isdir(d) else set()


def problem_of(title, branch, known):
    """The problem a pull request is for, or None: its title first, then its oma/biology-... branch."""
    m = TITLE_RE.match(str(title or ""))
    if m and m.group(1).lower() in known:
        return m.group(1).lower()
    b = BRANCH_RE.match(str(branch or ""))
    if b:
        # "<id>-<login>-<n>": ids and logins both have hyphens, so the longest known id the branch starts with wins
        rest = b.group(0)[len("oma/biology-"):]
        best = None
        for pid in known:
            if rest.startswith(pid + "-") and (best is None or len(pid) > len(best)):
                best = pid
        return best
    return None


def list_open(repo):
    """Every open pull request (number, title, author, created, branch), through gh's API: one call per 100."""
    out = subprocess.run(
        ["gh", "api", "--paginate", f"repos/{repo}/pulls?state=open&per_page=100&sort=created&direction=asc",
         "--jq", ".[] | [.number, .title, .user.login, .created_at, .head.ref] | @json"],
        capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        raise RuntimeError(f"gh api pulls failed: {out.stderr.strip()[:300]}")
    rows = []
    for line in out.stdout.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, list) and len(r) == 5:
            rows.append(r)
        if len(rows) >= MAX_PRS:
            break
    return rows


def build(rows, known, repo, now):
    idx, seen, per_author = {}, set(), {}
    for n, title, login, created, branch in sorted(rows, key=lambda r: r[0] if isinstance(r[0], int) else 0):
        if not isinstance(n, int) or n < 1 or not LOGIN_RE.match(str(login or "")):
            continue
        pid = problem_of(title, branch, known)
        if not pid:
            continue
        who = login.lower()
        if (who, pid) in seen or per_author.get(who, 0) >= PER_AUTHOR:
            continue
        seen.add((who, pid))
        per_author[who] = per_author.get(who, 0) + 1
        at = created if isinstance(created, str) and ISO_RE.match(created) else None
        idx.setdefault(pid, []).append({"pr": n, "by": login, "at": at})
    open_ = {pid: sorted(v, key=lambda x: x["pr"])[:PER_PROBLEM] for pid, v in sorted(idx.items())}
    return {"version": 1, "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "repo": repo, "open": open_}


def git(root, *args, check=True, **kw):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=check, **kw)


def published(root, branch):
    """The file now on the branch (None when the branch or file is missing)."""
    if git(root, "fetch", "-q", "--no-tags", "--depth", "1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}", check=False).returncode:
        return None
    r = git(root, "show", f"refs/remotes/origin/{branch}:{FILE}", check=False)
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None


def due(old, new, now):
    if not isinstance(old, dict) or old.get("open") != new["open"] or old.get("repo") != new["repo"]:
        return True
    try:
        at = dt.datetime.strptime(str(old.get("generated_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return True
    return (now - at).total_seconds() > REFRESH_MIN * 60


def publish(root, branch, data):
    """One commit holding only open-prs.json, pushed to <branch> (that branch only; main is never touched)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
        path = f.name
    try:
        blob = git(root, "hash-object", "-w", path).stdout.strip()
    finally:
        os.unlink(path)
    tree = git(root, "mktree", input=f"100644 blob {blob}\t{FILE}\n").stdout.strip()
    env = dict(os.environ, GIT_AUTHOR_NAME="github-actions[bot]", GIT_COMMITTER_NAME="github-actions[bot]",
               GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com",
               GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com")
    commit = subprocess.run(["git", "-C", root, "commit-tree", tree, "-m", f"{FILE}: open pull requests per problem [skip ci]"],
                            capture_output=True, text=True, check=True, env=env).stdout.strip()
    if branch in ("main", "master") or not re.match(r"^[a-z][a-z0-9-]{0,40}$", branch):
        raise SystemExit(f"refusing to publish to {branch!r}")
    git(root, "push", "-q", "--force", "origin", f"{commit}:refs/heads/{branch}")
    return commit


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.join(HERE, ".."))
    ap.add_argument("--out")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--branch", default="desk-index")
    a = ap.parse_args(argv)
    repo = os.environ.get("REPO", "")
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo):
        raise SystemExit("REPO=<owner/name> is needed")
    root = os.path.abspath(a.root)
    now = dt.datetime.now(dt.timezone.utc)
    data = build(list_open(repo), known_problems(root), repo, now)
    if a.out:
        with open(a.out, "w") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.write("\n")
    n = sum(len(v) for v in data["open"].values())
    if a.publish:
        if due(published(root, a.branch), data, now):
            print(f"published {publish(root, a.branch, data)[:12]} to {a.branch}: {n} open pull request(s) on {len(data['open'])} problem(s)")
        else:
            print(f"unchanged: {n} open pull request(s) on {len(data['open'])} problem(s); nothing pushed")
    else:
        print(json.dumps(data, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
