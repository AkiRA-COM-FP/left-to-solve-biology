#!/usr/bin/env python3
"""Per-author cap on pull requests being checked (check.yml, job route): at most CAP (10, the desk's lease cap) of an
author's open pull requests are checked at a time, the oldest ones; a newer one fails at once, before any Lean build or
sandbox run, and is checked once the author has fewer older pull requests open (push again or re-run its check).

    for P in 1 .. PAGES: gh api "repos/$REPO/issues?state=open&creator=$AUTHOR&sort=created&direction=asc&per_page=100&page=$P"
        (concatenated) | python3 -I tools/biology_cap.py --author <login> --pr <number> [--cap 10] [--truncated]

Reads the author's open issues (GitHub lists pull requests among them) from stdin, oldest first: one or more pages of
the author's own items (check.yml reads up to PAGES pages, never a listing of every pull request in the repository),
as one JSON array or several concatenated. Reading only the first page let an author with 100 older open issues (issues,
not pull requests) push the pull requests out of the page and escape the cap. --truncated: the workflow stopped at
PAGES full pages; an author with that many open items is over the cap. Exit 0: within the cap; 1: over it (the reason is
printed); 2: the listing is unreadable (the workflow then does not enforce the cap: a GitHub hiccup must not block
anyone).
"""
import argparse
import json
import sys

CAP = 10
PAGES = 10  # pages of 100 read by check.yml (keep in step with its loop)


def read_arrays(text):
    """Every item of one JSON array or of several concatenated ones (pages); ValueError for anything else."""
    dec, i, items = json.JSONDecoder(), 0, []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i == len(text):
            return items
        page, i = dec.raw_decode(text, i)
        if not isinstance(page, list):
            raise ValueError("not a list")
        items += page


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
    ap.add_argument("--truncated", action="store_true", help="the listing stopped at its page limit, still full")
    a = ap.parse_args(argv)
    try:
        items = read_arrays(sys.stdin.read())
    except ValueError as e:
        print(f"cannot read the listing ({e}): cap not enforced")
        return 2
    if a.truncated:
        print(f"{a.author} has more than {len(items)} open issues and pull requests here: at most {a.cap} pull requests "
              "are checked at a time. Close some, then push again or ask for a re-run of this check.")
        return 1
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
