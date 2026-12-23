#!/usr/bin/env python3
"""check-service-ids.py: every TactiQ service user has its fixed number.

Files on /data outlive an image and keep the number of their owner. When
useradd picks the number at build time, adding a service user moves the
others, and the files of one service belong to another after an update
(tactiq-os #376). conf/tactiq-service-ids.txt is the one list of numbers.

  check-service-ids.py                 the recipes of this repository: each
                                       user and group they create has the
                                       number of the list, by --uid and --gid
  check-service-ids.py --etc DIR       an image: DIR/passwd and DIR/group

Exit 0 if every check holds, 1 if one fails, 2 if the check did not run (no
list, no recipe that creates a user, no passwd). Users of a layer outside this
repository ("other" in the list) are reported in an image, not judged.
"""
import argparse
import os
import re
import shlex
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOW, HIGH = 90, 99
VAR = re.compile(r"^(USERADD_PARAM|GROUPADD_PARAM)(\S*?)\s*(\S?=\+?|=\.)\s*(.*)$")
# Options of useradd and groupadd that take a value and may appear here.
VALUE = {"--uid": "id", "-u": "id", "--gid": "gid", "-g": "gid", "--groups": "", "-G": "",
         "--shell": "", "-s": "", "--home-dir": "", "-d": "", "--home": "",
         "--comment": "", "-c": "", "--password": "", "-p": "", "--expiredate": "",
         "-e": "", "--key": "", "-K": "", "--base-dir": "", "-b": "", "--skel": "", "-k": ""}


class NotRun(Exception):
    pass


def load(path):
    ids = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise NotRun(f"cannot read the list: {e}") from e
    for n, line in enumerate(lines, 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        p = line.split()
        if len(p) != 3 or not p[1].isdigit() or p[2] not in ("here", "other"):
            raise NotRun(f"{path}:{n}: want <user> <number> here|other")
        num = int(p[1])
        if not LOW <= num <= HIGH:
            raise NotRun(f"{path}:{n}: {num} is outside {LOW} to {HIGH}")
        if p[0] in ids or num in [v[0] for v in ids.values()]:
            raise NotRun(f"{path}:{n}: user or number listed twice")
        ids[p[0]] = (num, p[2])
    if not ids:
        raise NotRun(f"{path}: empty list")
    return ids


def recipe_files(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in ("tests", "measurements"))
        for f in sorted(files):
            if f.endswith((".bb", ".bbappend", ".inc", ".bbclass")):
                yield os.path.join(d, f)


def assignments(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    out, joined, start = [], "", 0
    for n, line in enumerate(text.splitlines(), 1):
        if not joined:
            start = n
        if line.endswith("\\"):
            joined += line[:-1] + " "
            continue
        out.append((start, joined + line))
        joined = ""
    if joined:
        out.append((start, joined))
    for n, line in out:
        m = VAR.match(line.strip())
        if m:
            yield n, m[1], m[4].strip().strip("\"'")


def entries(value):
    """(name, own number or None) for each ';'-separated command."""
    for part in value.split(";"):
        words = shlex.split(part)
        if not words:
            continue
        opts, names, i = {}, [], 0
        while i < len(words):
            w = words[i]
            key, eq, val = w.partition("=")
            if w.startswith("-"):
                if key in VALUE:
                    if not eq:
                        i += 1
                        val = words[i] if i < len(words) else ""
                    opts[VALUE[key]] = val
            else:
                names.append(w)
            i += 1
        yield (names[-1] if names else "?"), opts


def check_recipes(ids, root):
    bad, seen = [], {}
    for path in recipe_files(root):
        rel = os.path.relpath(path, root)
        for n, var, value in assignments(path):
            for name, opts in entries(value):
                user = var == "USERADD_PARAM"
                num = opts.get("id") if user else opts.get("gid")
                kind = "user" if user else "group"
                seen.setdefault(name, set()).add(kind)
                if name not in ids:
                    bad.append(f"{rel}:{n}: {kind} {name} is not in the list")
                elif num is None:
                    bad.append(f"{rel}:{n}: {kind} {name} has no fixed number, the list says {ids[name][0]}")
                elif num != str(ids[name][0]):
                    bad.append(f"{rel}:{n}: {kind} {name} has {num}, the list says {ids[name][0]}")
    if not seen:
        raise NotRun(f"no recipe under {root} creates a user; the search is broken or in the wrong place")
    for name, (num, where) in ids.items():
        if where == "here" and seen.get(name) != {"user", "group"}:
            bad.append(f"list: {name} {num} is marked here, but the recipes create "
                       f"{' and '.join(sorted(seen.get(name, []))) or 'neither user nor group'}")
    return bad, len(seen)


def table(path):
    try:
        with open(path, encoding="utf-8") as f:
            rows = [x.rstrip("\n").split(":") for x in f if ":" in x]
    except OSError as e:
        raise NotRun(f"cannot read {path}: {e}") from e
    return [(r[0], r[2]) for r in rows if len(r) > 2]


def check_image(ids, etc):
    bad, judged = [], 0
    for fname, kind in (("passwd", "user"), ("group", "group")):
        rows = table(os.path.join(etc, fname))
        if "root" not in [r[0] for r in rows]:
            raise NotRun(f"{etc}/{fname} has no root entry; not an image's file")
        for name, num in rows:
            if name in ids:
                want, where = ids[name]
                if where == "other":
                    note = "as listed" if num == str(want) else f"the list reserves {want}"
                    print(f"note  {kind} {name} {num}: from another layer, {note}")
                    continue
                judged += 1
                if num != str(want):
                    bad.append(f"{fname}: {name} has {num}, the list says {want}")
            elif num.isdigit() and LOW <= int(num) <= HIGH:
                bad.append(f"{fname}: {name} has {num}, a number of the fixed range that the list does not give it")
    return bad, judged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=os.path.join(ROOT, "conf", "tactiq-service-ids.txt"))
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--etc")
    a = ap.parse_args()
    try:
        ids = load(a.ids)
        bad, count = check_image(ids, a.etc) if a.etc else check_recipes(ids, a.root)
    except NotRun as e:
        print(f"NOT CHECKED  {e}")
        return 2
    for b in bad:
        print(f"FAIL  {b}")
    if bad:
        return 1
    print(f"PASS  {count} {'entries of service users in the image' if a.etc else 'service users in the recipes'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
