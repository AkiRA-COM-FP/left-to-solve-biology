#!/usr/bin/env python3
"""Per-author cap on pull requests being checked (check.yml, job route): at most CAP (10, the desk's lease cap) of an
author's open pull requests are checked at a time, the oldest ones; a newer one fails at once, before any Lean build or
sandbox run, and is checked once the author has fewer older pull requests open (push again or re-run its check).

    gh api "repos/$REPO/issues?state=open&creator=$AUTHOR&sort=created&direction=asc&per_page=100" |
        python3 -I tools/biology_cap.py --author <login> --pr <number> [--cap 10]

Reads the author's open issues (GitHub lists pull requests among them) from stdin, oldest first: one API call, whatever
the number of pull requests in the repository. Exit 0: within the cap; 1: over it (the reason is printed); 2: the
listing is unreadable (the workflow then does not enforce the cap: a GitHub hiccup must not block anyone).
"""
import argparse
import json
import sys

CAP = 10


def over_cap(items, author, pr, cap=CAP):
    """The author's open pull requests older than `pr` (by number) when there are `cap` or more of them, else []."""
    older = sorted(i["number"] for i in items
                   if isinstance(i, dict) and "pull_request" in i and isinstance(i.get("number"), int)
                   and str((i.get("user") or {}).get("login", "")).lower() == author.lower() and i["number"] < pr)
    return older if len(older) >= cap else []


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--author", required=True)
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--cap", type=int, default=CAP)
    a = ap.parse_args(argv)
    try:
        items = json.load(sys.stdin)
        if not isinstance(items, list):
            raise ValueError("not a list")
    except ValueError as e:
        print(f"cannot read the listing ({e}): cap not enforced")
        return 2
    older = over_cap(items, a.author, a.pr, a.cap)
    if older:
        print(f"{a.author} has {len(older)} older open pull requests here (#{', #'.join(map(str, older[:12]))}"
              f"{', ...' if len(older) > 12 else ''}): at most {a.cap} are checked at a time. Finish or close some, then "
              "push again or ask for a re-run of this check.")
        return 1
    print(f"{a.author}: within the cap of {a.cap} open pull requests")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
