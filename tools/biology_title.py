#!/usr/bin/env python3
"""Which problem a contribution is for: from its file paths first, its title second, with exact instructions on failure.

    python3 -I tools/biology_title.py --title "<pull request title>" [--problems DIR] < paths.txt

Prints the problem id on stdout (exit 0), or one `::error::` line saying exactly what to change (exit 1). A title that
does not parse but agrees with nothing else prints a `::warning::` with the canonical title and is accepted.

Why tolerant: on the physics lane, strict title rules made checks skip pull requests without saying so, and nothing got
merged. The paths of a contribution (proofs/<id>.lean, evidence/<id>/..., notes/<id>/...) already name its problem; the
title is for people. So:
  - the id comes from the paths; they must name exactly one problem;
  - the title may be "Biology result: <id>", in any letter case, with "-" or no separator after "result", extra spaces,
    or a short suffix in brackets ("Biology result: <id> (attempt 2)");
  - a title that names a different problem than the paths is refused (it is probably a mistake: say which);
  - any other title (empty, free text) is accepted with a warning naming the canonical title.
Everything here is attacker-controlled: ids are whitelisted before they are printed.
"""
import argparse
import os
import re
import sys

ID = r"[a-z0-9][a-z0-9-]{2,99}"
ID_RE = re.compile(ID)
PATH_RE = re.compile(rf"^(?:proofs/({ID})\.lean|Statements/({ID})\.lean|evidence/({ID})/[^/]+/.+|notes/({ID})/[^/]+)$")
TITLE_RE = re.compile(rf"^\s*biology\s+results?\s*[:\-–]?\s*({ID})\s*(?:[\(\[][^\)\]]{{0,60}}[\)\]])?\s*$", re.I)


def canonical(pid):
    return f"Biology result: {pid}"


def ids_of(paths):
    out = set()
    for p in paths:
        m = PATH_RE.match(p.strip())
        if m:
            out.add(next(g for g in m.groups() if g))
    return out


def title_id(title):
    m = TITLE_RE.match(title or "")
    return m.group(1).lower() if m else None


def resolve(title, paths, known=None):
    """(id, warning, error): exactly one of id/error is set. `known`: the set of problem ids on the base branch."""
    paths = [p for p in paths if p.strip()]
    ids = ids_of(paths)
    tid = title_id(title)
    if not ids:
        return None, "", ("no contribution path names a problem: add proofs/<id>.lean, or evidence/<id>/<login>-<n>/ "
                          "(run.py, claim.json, README.md), or notes/<id>/<login>-<n>.md")
    if len(ids) > 1:
        return None, "", (f"one pull request per problem: these paths name {len(ids)} problems ({', '.join(sorted(ids))}); "
                          "split them into one pull request each")
    pid = ids.pop()
    if known is not None and pid not in known:
        return None, "", f"no problem '{pid}' on main: the id in the path must be a file name in problems/ without .json"
    if tid and tid != pid:
        return None, "", (f"the title names '{tid}' but the files are for '{pid}': retitle the pull request "
                          f"'{canonical(pid)}' (or move the files)")
    warning = "" if tid else f"title not in the usual form; the files say problem '{pid}': '{canonical(pid)}' is the canonical title"
    return pid, warning, ""


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--title", default="")
    ap.add_argument("--problems", help="directory of problems/<id>.json (the base branch's); checks the id exists")
    a = ap.parse_args(argv)
    known = None
    if a.problems:
        known = {f[:-5] for f in os.listdir(a.problems) if f.endswith(".json")}
    pid, warning, error = resolve(a.title, sys.stdin.read().splitlines(), known)
    if error:
        print(f"::error::{error}".replace("\n", " "))
        return 1
    if warning:
        print(f"::warning::{warning}", file=sys.stderr)
    print(pid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
