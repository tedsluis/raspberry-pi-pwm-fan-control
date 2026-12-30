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

## Phase 1: minimal working on Fedora 45 — in progress

Done on the workstation:

- `Containerfile` (base image by digest, lgpio wheel by hash); `Dockerfile`
  is a symlink to it and builds too.
- Two `--no-cache` builds for `linux/arm64` give the same Python (3.12.16),
  the same packages and the same `_lgpio` binary; image size 159 MB.
- `import lgpio` and `fan.py --help` work in the aarch64 image.
- `tools/pwm_probe.py`: the measurement script for the Pi. It is piped into a
  container over ssh, so nothing is installed on the host.

Fan connected by the owner on 2026-12-30 (pins 4, 6, 12), with the Pi
running. Read at 21:05 with the line still released: 38.5 to 40.4 °C, about
5 °C below the baseline. That suggests the fan runs with a released line; to
be confirmed by the owner's observation.

Waiting for: the owner's approval to load the image on the Pi and run the
test containers.

Next steps on the Pi, in this order:

1. `podman save localhost/fan-p1-1 | ssh … podman load`.
2. `pwm_probe.py states`: released, 100 %, 0 %, released. Owner reports what
   the fan does in each step.
3. Unchanged `fan.py --verbose`.
4. `pwm_probe.py freqs 10000 1000 100 50 25`: CPU use and whether the speed
   differs from full.
5. `pwm_probe.py start FREQ 10 20 30 40 50` at the best frequency.
6. Remove the test image from the Pi unless agreed otherwise.

Throw-away images on the workstation: `localhost/fantest-a`, `fantest-b2`,
`fantest-b3`, `fan-p1-2`, `fan-p1-df` (may be removed); `fan-p1-1` is the
image for the Pi test.

## Phase 2: the script — not started

## Phase 3: service and test on the Pi — not started

## Phase 4: hardening and packaging — not started

## Phase 5: documentation and handover — not started
