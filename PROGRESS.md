# Progress

Working log for the modernisation of this repository. Read this first in
every session. The assignment itself is in the owner's prompt; decisions are
in [`docs/decisions.md`](docs/decisions.md), evidence in
[`docs/analyse.md`](docs/analyse.md).

Branch: `modernize-fedora45` (not pushed).

## Standing rules (short)

- Any change on the Pi needs the owner's explicit approval, per action.
  Reading is allowed.
- No push, tag, release or image publication without approval.
- Physical work is done by the owner.
- Abort a test above 75 °C with the fan at full speed.
- Pi: `ssh -i ~/.ssh/id_rsa -o IdentitiesOnly=yes root@192.168.11.139`.
  Never read the key itself.
- The Pi is managed from `~/git/raspberry-fedora-piaware`; that repository is
  not changed.

## Phase 0: analysis — done, waiting for approval

Status: delivered 2026-12-30. Nothing was changed on the Pi.

- All 13 confirmed findings located in the code; 8 additional findings.
- H14 (lgpio on Python 3.15): confirmed. The PyPI sdist does not compile on
  Python 3.15; the upstream git source does with four compiler defines; the
  3.12 wheel works in `python:3.12-slim`.
- H15 (GPIO ABI): lg uses v2 only; the kernel offers v2 (and v1).
- H16 (software PWM under load) and H17 (released line): to be measured in
  phase 1.
- The Pi: Fedora 45, kernel 7.3.11, Podman 6.2.1, SELinux enforcing,
  `/dev/gpiochip0` = `pinctrl-bcm2711`, GPIO 18 free, no fan control and no
  node-exporter present.
- Baseline without a fan, normal load, 16 minutes: 43.3 to 46.3 °C, average
  44.7 °C.

Open questions for the owner:

1. Approve the base image (D4: `python:3.12-slim` with the wheel)?
2. Approve D5, D6, D8 details, D9 and D10?
3. Metrics on this Pi: leave `--node-exporter` off, since no node-exporter is
   installed (D12)?
4. Approve the wiring: red → pin 4, black → pin 6, blue → pin 12.

## Phase 1: minimal working on Fedora 45 — not started

Next step after approval: write `Containerfile` for the approved base image,
build for aarch64, test `import lgpio` and `fan.py --help` on the
workstation. Then ask the owner to connect the fan, and ask approval for the
first test on the Pi.

Measurements to record: reaction to unchanged `fan.py --verbose`; fan at 0 %,
100 % and released line; usable frequencies and start-up duty; CPU use at
10 kHz and lower.

Throw-away images from phase 0 on the workstation: `localhost/fantest-a`,
`fantest-b2`, `fantest-b3` (may be removed).

## Phase 2: the script — not started

## Phase 3: service and test on the Pi — not started

## Phase 4: hardening and packaging — not started

## Phase 5: documentation and handover — not started
