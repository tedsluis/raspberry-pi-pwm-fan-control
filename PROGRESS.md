# Progress

Working log for the modernisation of this repository. Read this first in
every session. The assignment itself is in the owner's prompt; decisions are
in [`docs/decisions.md`](docs/decisions.md), evidence in
[`docs/analyse.md`](docs/analyse.md).

Branch: `modernize-fedora45` (not pushed).

## Standing rules (short)

- Tests of this service on the Pi (test containers, measurements, loading a
  test image) need no approval per action: the owner said on 2026-12-30 "test
  everything yourself, I do not want to keep approving". Interpretation, not
  the owner's words: rebooting, other services, the device tree, package
  updates and anything outside this service still need explicit approval.
- The fan is in the attic and cannot be seen or heard. Judge it by the CPU
  temperature; do not ask the owner to observe it.
- No push, tag, release or image publication without approval.
- Physical work is done by the owner.
- Abort a test above 75 °C with the fan at full speed.
- Pi: `ssh -i ~/.ssh/id_rsa -o IdentitiesOnly=yes root@192.168.11.139`.
  Never read the key itself.
- The Pi is managed from `~/git/raspberry-fedora-piaware`; that repository is
  not changed.

## Phase 0: analysis — done, approved 2026-12-30

Delivered in `docs/analyse.md` and `docs/decisions.md`. The owner approved
the base image (D4), D5, D6, D8, D9, D10, metrics off on this Pi (D12) and
the wiring. Baseline without a fan, normal load, 16 minutes: 43.3 to 46.3 °C,
average 44.7 °C.

## Phase 1: minimal working on Fedora 45 — done, waiting for approval

- `Containerfile` on `python:3.12-slim` (digest) with the lgpio wheel (hash);
  `Dockerfile` is a symlink. Two builds give identical contents; 159 MB.
- Fan connected by the owner on 2026-12-30 (pins 4, 6, 12).
- Measurements in `docs/measurements.md`. In short: low = off, high = on;
  released = last state unless the pull-up is configured, then on; 10 kHz
  costs 27 % of a core and does not cool at a low duty; 100 Hz costs 0.8 %
  and is controllable; starts at 40 %.
- New decisions proposed: D7 (pull-up as fail-safe) and D11 (100 Hz,
  `--fan-low=40`, optional kick).

State of the Pi after phase 1: no fan service, no test image, no files.
GPIO 18 is released with the pull-up configured, so the fan runs at full
speed. That bias lasts until the next reboot.

Open: start from standstill below 40 % was not established.

## Phase 2: the script — not started

Next step after approval: tests first (pytest with a fake lgpio), then the
rewrite of `fan.py` with argparse, chip detection, hysteresis, pull-up,
signal handling, atomic metrics and logging.

## Phase 3: service and test on the Pi — not started

## Phase 4: hardening and packaging — not started

## Phase 5: documentation and handover — not started
