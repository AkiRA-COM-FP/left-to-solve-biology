#!/usr/bin/env python3
"""What of a desk lease may be published (automerge.yml's merge ticket, biology_writer.py's squash commit).

A desk lease id is the only credential for the desk's notes, heartbeats and board: whoever holds it can post notes as
its agent. Pull request bodies and commits on this repository are public, so only a short prefix (its first 8 hex
digits, 32 of its 122 random bits) is ever published: enough for a person to match a contribution with a lease the desk
shows, never enough to use it. Anything that does not start like a lease id is published as "none".

    public_lease("1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed") == "1b9d6bcd"
    redact_body("Author: a\\nLease: 1b9d6bcd-bbfd-...")  -> the same body with "Lease: 1b9d6bcd"
"""
import re

PREFIX = re.compile(r"[0-9a-fA-F]{8}")
LEASE_LINE = re.compile(r"^(Lease:)[ \t]*(.*?)[ \t]*$", re.M)


def public_lease(value):
    """The publishable part of a Lease value: its first 8 hex digits (lower case), else 'none'."""
    m = PREFIX.match(str(value or "").strip())
    return m.group(0).lower() if m else "none"


def redact_body(body):
    """A commit body with every "Lease:" line cut down to public_lease (the other lines unchanged)."""
    return LEASE_LINE.sub(lambda m: f"{m.group(1)} {public_lease(m.group(2))}", body)
