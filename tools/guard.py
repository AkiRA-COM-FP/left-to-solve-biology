#!/usr/bin/env python3
"""Check one biology submission with Lean and print a JSON verdict.

    python3 -I tools/guard.py proofs/<id>.lean       a proof: must prove Statements/<id>.lean exactly
    python3 -I tools/guard.py Statements/<id>.lean   a statement: must compile and declare the expected theorem
    options: --root DIR (repository root, default: this script's parent), --lake PATH, --timeout SECONDS,
             --static-only (the text checks only, no Lean)

A proof is accepted only when all of these hold:
  1. the path is proofs/<id>.lean, problems/<id>.json exists and Statements/<id>.lean exists;
  2. the text, comments and strings removed, has no `sorry`, `admit`, `axiom`, `native_decide`, no
     metaprogramming or syntax extension (macro, elab, syntax, notation, run_cmd, #eval, #exit, ...), no
     `set_option` outside a short allowlist, and imports only Mathlib and the problem's statement module;
  3. it compiles with `lake env lean`, followed by lines this script appends: an `example` that re-states the
     statement's exact type (`type_of% @_root_.Bio.<ident>.statement`) and must be closed by
     `_root_.Bio.<ident>.proof`, then a secret marker and `#print axioms _root_.Bio.<ident>.proof`;
  4. after the marker there is exactly one axiom report, from the appended command, listing only
     propext, Classical.choice and Quot.sound.
Exit status: 0 accepted, 1 rejected, 2 checker fault.
"""
import json
import os
import re
import secrets
import subprocess
import sys

ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,99}$")
# Keywords refused anywhere in the code (not as part of a dotted name such as `List.prefix`). Every entry that can run
# code at elaboration time is here: such code could print a forged `#print axioms` report (the kernel audit below) and
# exit before the real one. `by_elab` is listed in its own right: the leading `by_` means the `elab` entry's lookbehind
# (no word char before) never matches it. The maths lane's tools/lint.py bans `by_elab` the same way.
FORBIDDEN = [
    "sorry", "admit", "axiom", "native_decide", "unsafe", "implemented_by", "extern", "opaque",
    "macro", "macro_rules", "syntax", "elab", "elab_rules", "declare_syntax_cat", "notation",
    "infix", "infixl", "infixr", "prefix", "postfix", "initialize", "builtin_initialize",
    "run_cmd", "run_tac", "run_elab", "run_meta", "by_elab",
]
SET_OPTION_OK = re.compile(r"^(maxHeartbeats|maxRecDepth|synthInstance\.maxHeartbeats|synthInstance\.maxSize|"
                           r"linter\.[A-Za-z0-9_.]+|pp\.[A-Za-z0-9_.]+|warningAsError|tactic\.hygienic)$")


def ident_of(pid):
    return pid.replace("-", "_")


def strip_comments_and_strings(src):
    """The code of a Lean file with comments, strings and char literals blanked (newlines kept)."""
    out, i, n = [], 0, len(src)
    while i < n:
        if src.startswith("--", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            i = j
        elif src.startswith("/-", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("-/", i):
                    depth, i = depth - 1, i + 2
                elif src.startswith("/-", i):
                    depth, i = depth + 1, i + 2
                else:
                    if src[i] == "\n":
                        out.append("\n")
                    i += 1
            if depth:
                return None  # unterminated comment
            out.append(" ")
        elif src[i] == '"':
            i += 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
            if i >= n:
                return None  # unterminated string
            i += 1
            out.append(' "" ')
        elif src[i] == "'" and i + 2 < n and (src[i + 2] == "'" or (src[i + 1] == "\\" and i + 3 < n and src[i + 3] == "'")):
            # a char literal such as 'a' or '\n' (not a primed identifier like h')
            if i > 0 and (src[i - 1].isalnum() or src[i - 1] in "_'.!?"):
                out.append(src[i]); i += 1
            else:
                i += 4 if src[i + 1] == "\\" else 3
                out.append(" ")
        else:
            out.append(src[i]); i += 1
    return "".join(out)


def static_problems(code, kind, pid):
    """Text checks on the comment-free code. kind: 'proof' or 'statement'."""
    errs = []
    for w in FORBIDDEN:
        if kind == "statement" and w == "sorry":
            continue
        if re.search(r"(?<![\w.'!?])%s(?![\w'!?])" % re.escape(w), code):
            errs.append("forbidden: %s" % w)
    # Every `#` command (#eval, #exit, #print, ...): a proof needs none, and #exit would skip the audit.
    for h in sorted(set(re.findall(r"(?<![\w.])#[A-Za-z_]\w*", code))):
        errs.append("forbidden command: %s" % h)
    if re.search(r"\beval%", code):
        errs.append("forbidden: eval%")
    for m in re.finditer(r"\bset_option\s+([^\s]+)", code):
        if not SET_OPTION_OK.match(m.group(1)):
            errs.append("set_option %s is not allowed" % m.group(1))
    allowed_stmt = {"Statements.«%s»" % pid, "Statements." + ident_of(pid)} if kind == "proof" else set()
    for m in re.finditer(r"^\s*import\s+(\S+)", code, re.M):
        mod = m.group(1)
        if mod == "Mathlib" or mod.startswith("Mathlib.") or mod.startswith("Biology.") or mod == "Biology" or mod in allowed_stmt:
            continue
        errs.append("import %s is not allowed (only Mathlib, Biology and the problem's own statement)" % mod)
    if kind == "statement" and len(re.findall(r"\bsorry\b", code)) != 1:
        errs.append("a statement file has exactly one sorry: the body of its theorem")
    return errs


def verdict(v, reason, log="", code=0):
    print(json.dumps({"verdict": v, "reason": reason, "log": log[-6000:]}, ensure_ascii=False))
    return code


def lean_messages(stdout):
    msgs = []
    for line in stdout.splitlines():
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and isinstance(m.get("data"), str):
            msgs.append(m)
    return msgs


def render(msgs, stderr):
    lines = []
    for m in msgs:
        p = m.get("pos") or {}
        lines.append("%s:%s:%s: %s: %s" % (os.path.basename(str(m.get("fileName"))), p.get("line"), p.get("column"),
                                          m.get("severity"), m["data"].rstrip()))
    if stderr:
        lines.append(stderr)
    return "\n".join(lines)


def main(argv):
    args, opts, i = [], {"root": None, "lake": "lake", "timeout": "1800"}, 0
    static_only = False
    while i < len(argv):
        a = argv[i]
        if a == "--static-only":
            static_only = True; i += 1
        elif a in ("--root", "--lake", "--timeout") and i + 1 < len(argv):
            opts[a[2:]] = argv[i + 1]; i += 2
        else:
            args.append(a); i += 1
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    root = os.path.abspath(opts["root"] or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    path = args[0]
    m = re.fullmatch(r"(proofs|Statements)/([^/]+)\.lean", path)
    if not m or not ID_RE.match(m.group(2)):
        return verdict("rejected", "the file must be proofs/<id>.lean or Statements/<id>.lean (lower-case letters, digits, -)", code=1)
    kind = "proof" if m.group(1) == "proofs" else "statement"
    pid = m.group(2)
    ident = ident_of(pid)
    if not os.path.isfile(os.path.join(root, "problems", pid + ".json")):
        return verdict("rejected", "no problem problems/%s.json" % pid, code=1)
    stmt_path = os.path.join(root, "Statements", pid + ".lean")
    if kind == "proof" and not os.path.isfile(stmt_path):
        return verdict("rejected", "problem %s has no reviewed Lean statement yet (Statements/%s.lean): nothing to prove against" % (pid, pid), code=1)
    full = os.path.join(root, path)
    if os.path.islink(full) or not os.path.isfile(full):
        return verdict("rejected", "%s is not a regular file" % path, code=1)
    try:
        src = open(full, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        return verdict("rejected", "cannot read %s as UTF-8: %s" % (path, e), code=1)
    if len(src) > 500_000:
        return verdict("rejected", "file over 500 kB", code=1)
    code = strip_comments_and_strings(src)
    if code is None:
        return verdict("rejected", "unterminated comment or string", code=1)
    errs = static_problems(code, kind, pid)
    want_decl = "Bio.%s.%s" % (ident, "proof" if kind == "proof" else "statement")
    if errs:
        return verdict("rejected", "; ".join(errs), code=1)
    if static_only:
        return verdict("accepted", "static checks passed (Lean not run)")

    nonce = "BIO_AUDIT_" + secrets.token_hex(16)
    if kind == "proof":
        tail = ("\nexample : type_of% @_root_.Bio.{i}.statement := _root_.Bio.{i}.proof\n"
                "#print \"{n}\"\n#print axioms _root_.Bio.{i}.proof\n").format(i=ident, n=nonce)
    else:
        tail = "\n#check @_root_.Bio.{i}.statement\n#print \"{n}\"\n#print axioms _root_.Bio.{i}.statement\n".format(i=ident, n=nonce)
    sub = os.path.join(root, "BioSubmission_%d.lean" % os.getpid())
    body = src + "\n" + tail
    audit_line = body.count("\n")  # the last line holds the audit command (body ends with a newline)
    with open(sub, "w", encoding="utf-8") as f:
        f.write(body)
    cmd = [opts["lake"], "env", "lean", "--json", "-DautoImplicit=false", "-DrelaxedAutoImplicit=false", sub]
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=int(opts["timeout"]))
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        os.unlink(sub)
        return verdict("rejected", "timeout: over %s seconds" % opts["timeout"], code=1)
    except OSError as e:
        os.unlink(sub)
        return verdict("fault", "could not run lake: %s" % e, code=2)
    os.unlink(sub)
    msgs = lean_messages(out)
    log = render(msgs, err)
    if "out of memory" in err:
        return verdict("fault", "Lean ran out of memory", log, 2)
    errors = [x for x in msgs if x.get("severity") == "error"]
    if rc != 0 or errors:
        return verdict("rejected", "does not compile (Lean exit %d)" % rc, log, 1)

    def at(x, line):
        pos = x.get("pos") or {}
        return (os.path.abspath(str(x.get("fileName"))) == sub and x.get("severity") == "information"
                and pos.get("line") == line and pos.get("column") == 0)
    marks = [k for k, x in enumerate(msgs) if x["data"].strip() == nonce and at(x, audit_line - 1)]
    if len(marks) != 1:
        return verdict("rejected", "no axiom report (the appended audit did not run)", log, 1)
    reports = [x for x in msgs[marks[0] + 1:] if re.search(r"depends? on (any )?axioms", x["data"])]
    if len(reports) != 1 or not at(reports[0], audit_line):
        return verdict("rejected", "no unique axiom report after the marker", log, 1)
    rep = reports[0]["data"].strip()
    q = re.escape("'%s'" % want_decl)
    if re.fullmatch(q + r" does not depend on any axioms", rep):
        axioms = set()
    else:
        r = re.fullmatch(q + r" depends on axioms: \[([^\]]*)\]", rep, re.S)
        if not r:
            return verdict("rejected", "unexpected axiom report: %s" % rep[:300], log, 1)
        axioms = {a.strip() for a in r.group(1).replace("\n", " ").split(",") if a.strip()}
    if kind == "statement":
        bad = axioms - ALLOWED_AXIOMS - {"sorryAx"}
        if bad:
            return verdict("rejected", "statement uses forbidden axioms: %s" % ", ".join(sorted(bad)), log, 1)
        return verdict("accepted", "the statement compiles and declares %s; it still needs a human review of the translation" % want_decl, log)
    bad = axioms - ALLOWED_AXIOMS
    if bad:
        return verdict("rejected", "uses forbidden axioms: %s" % ", ".join(sorted(bad)), log, 1)
    return verdict("accepted", "kernel accepted; proves Statements/%s.lean exactly; axioms within propext, Classical.choice, Quot.sound" % pid, log)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
