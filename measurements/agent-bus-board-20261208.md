# Development image: no AI agent domain reaches a serial or raw USB device (2026-12-08)

Board check of assertion 11 of `tactiq_fixes` (tactiq-os-selinux #40): an AI
agent domain opens no serial device and no raw USB device. The assertion is a
`neverallow`, so the build already refuses a policy that breaks it
(tactiq-os-selinux `ebbcf12`, proof in the commit). This run reads the policy
the kernel of the board has loaded and checks that it holds there too.

## Result

- The policy loaded on the board grants no AI agent domain (`tactiq_refagent_t`,
  the only member of `tactiq_ai_agent_domain` at `7381f04`) any of `open read
  write append ioctl map` on a character device of type `tty_device_t`,
  `usbtty_device_t`, `virtio_device_t`, `usb_device_t`, or of any type found on
  the board's serial and USB device nodes (`user_tty_device_t` included).
  Conditional rules are counted in both branches; booleans are not consulted.
- The control found grants: `getty_t` reaches `tty_device_t` and
  `user_tty_device_t`, so the same search does find a grant where one exists.
- The boolean `init_daemons_use_tty` is in the policy, off, and no rule under
  it reaches a bus device (patch 0006 on the board). On an upstream reference
  policy the same check fails on that boolean's true branch (Self-test).
- `tactiq_refagent_t` is not a permissive domain. SELinux enforcing.

`check.log` is the run. Exit status 0.

## What ran

- Image on the board: `tactiq-image-dev`, stamp `20261207221226`, the image of
  `cleanup-board-20261208.md` (tactiq-os `main` at `3953143`, tactiq-os-selinux
  `main` at `7381f04`). Identified by the boot partition of slot A read on the
  board, sha256
  `d6d3d113a6af8ff3c369eab04dc96d0120ed215be9effcc41f8fb0fa5389cd12`, the
  value written in that run; the `fitImage` there carries the verity root hash
  of the root file system. `/etc/tactiq-release` does not tell images apart
  (it names the release identity, `v2.1.0-rc15`).
- Board: Radxa ROCK 5A, slot A, SELinux enforcing (`board-session.log`).
- `policy-board.bin`: `/sys/fs/selinux/policy` copied on the board to a USB
  drive, sha256
  `2722872d86d581df2b342d8a44eca32b02e22c087dc43af63fbb82c33a6668ec` on the
  board and on the PC. This is the policy as loaded, not the file on disk.
- `nodes-board.txt`: `ls -lZ` of `/dev/ttyS*`, `/dev/ttyFIQ*`, `/dev/ttyUSB*`,
  `/dev/ttyACM*` and `/dev/bus/usb`. Only character device lines are read.
- `policy-board.v33`: the same policy written as version 33 by
  `checkpolicy -b -M -c 33` of `checkpolicy-native` from `dev-build` (version
  35). The board's policy is version 35; setools 4.4.4 with libsepol 3.5 reads
  up to 33. The conversion printed no warning: the policy uses nothing that
  version 33 cannot hold.
- `scripts/check-agent-bus.py` with
  `--src recipes-security/refpolicy/files` of tactiq-os-selinux `7381f04`
  (agent domains: every `typeattribute X tactiq_ai_agent_domain` there) and
  `--nodes nodes-board.txt`.

## Why the check reads a policy and not an attempt

A compiled policy keeps no attribute that only rules expand:
`tactiq_ai_agent_domain` and `serial_device` are not in the kernel policy. The
agent domains and the bus types therefore come from the source at the image's
pin and from the labels on the board's nodes.

An attempt by the reference agent to open a tty would not show the policy. The
policy keeps the false branch of `init_daemons_use_tty`, which is
`dontaudit` on every tty for daemons, so a refusal leaves no AVC record. The
unit of `tactiq-refagent` runs under `DynamicUser=` (the nodes are
`root:dialout 0660`) and with `ProtectClock=yes`, which restricts device
access through the cgroup; either refuses before SELinux is asked, and the
errno does not say which did. An attempt that can fail belongs with a tool
that reaches a bus, in its own unit.

## Self-test

The check was run on `selinux-policy-default` 2:2.20240202-1 (Debian
reference policy, version 33) with one of four CIL modules added
(`selftest/`), `nodes.txt` holding a `tty_device_t`, a `user_tty_device_t` and
a `usb_device_t` node:

| module | what it adds to `tactiq_refagent_t` | result |
|---|---|---|
| `agent-clean.cil` | a domain in `tactiq_ai_agent_domain`, no grant | PASS |
| `agent-grant.cil` | `allow ... tty_device_t (chr_file (open read))` | FAIL, that rule |
| `agent-daemon.cil` | the `daemon` attribute | FAIL, `if (init_daemons_use_tty) branch True` |
| `agent-permissive.cil` | `typepermissive` | FAIL, permissive |

The third row is the path patch 0006 removed: on the upstream policy a daemon
gets every tty under that boolean. Before the board run the conversion step
was tried on the same policy (33 to 31): the check gave the same result on
the converted file, the conditional rule included.

## Open

`/dev/ttyS2`, the console, carries `user_tty_device_t` after a login. That type
is not in `serial_device`, so assertion 11 does not name it. No agent domain
has a grant to it on this board; that holds because no rule gives one, not
because the build forbids it.

## Files

- `board-session.log`: the console (PuTTY, Copy All): enforcing mode, slot,
  the copy of the policy, the node listing, `/etc/tactiq-release`, the boot
  partition sum. The file names on the drive carry the date 20261204 from the
  command text; the run was on 2026-12-08.
- `policy-board.bin`, `policy-board.v33`, `nodes-board.txt`, `check.log`.
- `selftest/`: the four modules, `nodes.txt`, and the result of each run.
