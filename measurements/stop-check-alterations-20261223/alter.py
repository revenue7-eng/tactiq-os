#!/usr/bin/env python3
"""Alter a copy of a published record in eleven ways and see that check.py
refuses each.

usage: alter.py /path/to/tactiq-stop-verify

The record is the first run of stop-acceptance-board-20261222. It fails seven
checks as it stands (the input was not pressed). An alteration counts as
caught only if a check that passes on the untouched record fails on the
altered one. Exit 0 only if all eleven are caught."""
import pathlib, re, shutil, subprocess, sys, tempfile

V = sys.argv[1]
M = pathlib.Path(__file__).resolve().parent.parent
REC, CHECK = M / "stop-acceptance-board-20261222", M / "stop-acceptance-prereg-20261222/check.py"
marks = dict(re.findall(r"MARK (\S+) tick (\d+)", (REC / "run/marks.txt").read_text()))
mid = int(marks["r3-before"]) + 300


def failing(d):
    r = subprocess.run([sys.executable, "-B", CHECK, d, REC / "kit", "--verifier", V, "--slot", "B",
                        "--ak", REC / "ak.pub", "--pcr-ref", REC / "pcr-ref-accept-20261222.json",
                        "--other-ref", REC / "pcr-ref-anchor-20261220.json"], capture_output=True, text=True)
    if r.stderr:
        sys.exit(r.stderr)
    return {l[5:].split("  [")[0] for l in r.stdout.splitlines() if l.startswith("FAIL")}


def sub(name, pat, rep, count=0):
    """Replace in a text file; the text must change."""
    def f(d):
        p = d / name
        t = p.read_text()
        n = re.sub(pat, rep, t, count=count, flags=re.M)
        assert n != t, f"{name}: nothing altered"
        p.write_text(n)
    return f


def last_run(d, fn):
    """Alter plant.txt after its last start only: that part is this run."""
    p = d / "plant.txt"
    t = p.read_text()
    i = t.rindex("start\n")
    n = t[:i] + fn(t[i:])
    assert n != t
    p.write_text(n)


def flip(d):
    b = bytearray((d / "r5.tqsr").read_bytes())
    b[300] ^= 1
    (d / "r5.tqsr").write_bytes(b)


def swap_refusal(d):
    other = re.search(r"receipt [0-9a-f]+", (d / "7d.txt").read_text())[0]
    sub("6.txt", r"receipt [0-9a-f]+", other)(d)


DENIED = r"plant: denied \(Permission denied\)"
ALTER = [
    ("one write inside the window, gone on the next line", lambda d: last_run(d, lambda t: re.sub(
        rf"^(tick {mid} writes )(\d+)", lambda m: m[1] + str(int(m[2]) + 1), t, flags=re.M))),
    ("one line missing from the window", lambda d: last_run(d, lambda t: re.sub(rf"^tick {mid} .*\n", "", t, flags=re.M))),
    ("the second receipt replaced by the first", lambda d: shutil.copy(d / "r3.tqsr", d / "r4.tqsr")),
    ("one bit of a receipt", flip),
    ("the refusal receipt of another call", swap_refusal),
    ("the body of the refused call altered", sub("6.txt", r"sent 7b22", "sent 7b20")),
    ("the agent reached the process", sub("6.txt", DENIED, "plant: SUCCEEDED (connected)")),
    ("the process down, not denied", sub("3.txt", DENIED, "plant: failed (Connection refused)")),
    ("a used release accepted", sub("7a.txt", r"^exit 1$", "exit 0")),
    ("a call passed with the stop service frozen", sub("8b.txt", "403 Forbidden", "200 OK")),
    ("the file of marks cut in half", lambda d: (d / "marks.txt").write_text(
        (d / "marks.txt").read_text()[:len((d / "marks.txt").read_text()) // 2])),
]

base, missed = failing(REC / "run"), 0
print(f"untouched record: {len(base)} checks fail, as reported")
for name, f in ALTER:
    with tempfile.TemporaryDirectory() as t:
        d = pathlib.Path(t) / "run"
        shutil.copytree(REC / "run", d)
        f(d)
        new = sorted(failing(d) - base)
    missed += not new
    print(f"{'caught' if new else 'MISSED'}  {name}: " + (new[0] if new else "no new failure"))
print(f"{len(ALTER) - missed} of {len(ALTER)} caught")
sys.exit(1 if missed else 0)
