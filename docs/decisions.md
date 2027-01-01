# Decisions

Each decision has a status: **fixed** (given by the owner), **proposed**
(recommended, waiting for the owner's approval), **approved** or **open**
(needs a measurement or an answer first). The evidence is in
[`analyse.md`](analyse.md).

## D1. Target platform — fixed

Raspberry Pi 4B, Fedora 45, aarch64. Other models and distributions are not
broken on purpose and not tested. The Pi 5 has its own fan connector and is
out of scope; it is only documented.

## D2. Control line — fixed

GPIO 18 (BCM), physical pin 12. No other line is driven.

Reason: it is the default of this repository, and the line is free on the
target Pi. GPIO 14, the default for this fan on Raspberry Pi OS, is in use
there as the UART transmit pin (`enable_uart=1`, pin muxed to
`fe215040.serial`).

## D3. No device-tree overlays — fixed

The control stays in user space through `/dev/gpiochipN`. If software PWM turns
out to be unusable, alternatives are presented to the owner; no overlay is
chosen without approval.

## D4. Base image — approved 2026-12-30

**Decision: `docker.io/library/python:3.12-slim`, pinned by digest, with
the lgpio wheel from PyPI.**

| | A: `python:3.12-slim` + wheel | B: `fedora:45` build stage + `fedora-minimal:45` |
|---|---|---|
| Image size (aarch64, measured) | 159 MB | 220 MB |
| Compiler in the build | no | yes (gcc, swig, python3-devel) |
| lgpio | prebuilt wheel 0.2.2.0 | built from upstream git, pinned commit |
| Patches | none | four `-D` compatibility macros, see analysis |
| Python | 3.12 (security fixes until October 2028) | 3.15 |
| Base maintained until | Python 3.12 end of life | Fedora 45 end of life, 2027-12-08 |
| Updates | Renovate bumps the digest | Renovate bumps the digest; each new Fedora brings a new Python and SWIG, which can break the build again |

Reason: A is smaller, needs no compiler and no patch, and has the longer
support window. The container does not have to match the host distribution:
it only uses the kernel's GPIO character device. B is proven to work (see the
analysis) and is kept as the documented fallback for the day lgpio has no
wheel for a supported Python.

## D5. lgpio source — approved 2026-12-30

PyPI wheel `lgpio==0.2.2.0` for CPython 3.12 on aarch64, installed with
`--only-binary` and a pinned hash. Fedora has no lgpio package. The source
distribution on PyPI does not compile on Python 3.15.

## D6. Chip detection — approved 2026-12-30

`fan.py` looks for the GPIO chip by label (`pinctrl-bcm2711`, and
`pinctrl-bcm2835` for older models) among the `/dev/gpiochip*` devices it can
see. A new option forces a chip number. If no label matches, it falls back to
chip 0 with a warning, which is the old behaviour.

The Quadlet passes exactly one device. On the target Pi the header chip is
`/dev/gpiochip0`. How the install script handles a host where the number
differs is decided in phase 3.

Changed in 2.1.0 (2027-01-01, after the review): without a matching label
the script stops instead of falling back to chip 0, because line 18 of an
unknown chip may be connected to anything. `--gpio-chip` still accepts any
chip.

## D7. Behaviour on failure — approved 2026-12-30

Requirement (fixed): on any error, on stop and on an unreadable temperature
the fan runs.

Measured (see [`measurements.md`](measurements.md)): low is off, high is on.
A released line keeps the fan in its last state with the default pull-down,
and turns the fan on when the internal pull-up is configured. The pull-up
stays after the line is released, also after SIGKILL.

Proposed design:

- The line is claimed with the internal pull-up. From then on every way of
  losing the process, including SIGKILL and a crash of the container, ends
  with the fan on.
- On SIGTERM, SIGINT, an unexpected exception or an unreadable temperature
  the script sets 100 % itself before it exits or, for the temperature,
  while it keeps trying.
- Residual risk: between a reboot and the start of the service the pin has
  its default pull-down. The fan was on in that situation when it was first
  connected, but that state is not guaranteed. Checked in phase 3 at the
  reboot test.

Added 2027-01-01, after the review: this is best effort and the README now
says so. The pull-up helps only after the script has claimed the line once;
before that, and on hardware other than the official Case Fan on a Pi 4B,
nothing was measured. The owner accepted best effort, with the temperature
alarm as the net, and decided against a hardware solution, a watchdog and
measurements with an oscilloscope or tachometer.

## D8. Service form — fixed (Quadlet), details approved 2026-12-30

A Quadlet `.container` unit, as for everything else on the target Pi.

Proposed details:

- systemd alone manages restarts (`Restart=on-failure`); no Podman restart
  policy.
- `DefaultDependencies=false` in the `[Quadlet]` section, because Quadlet
  otherwise adds `After=network-online.target`. Cooling does not need the
  network.
- `Pull=never` and an image reference that is already in local storage, so
  starting never downloads anything.
- SELinux stays enforcing with labels enabled. On the target Pi the boolean
  `container_use_devices` is already on (set by the PiAware playbook for the
  SDR sticks). Whether the GPIO device needs it is verified in phase 1.

## D9. Installation without a container — approved 2026-12-30

**Decision: no separate packaging.** `fan.py` stays a single file with
one dependency, and the README gets a short section on running it in a
virtual environment. A package or a second service form would double the
testing for little gain.

## D10. Getting the image onto the Pi before publication — approved 2026-12-30

Build on the workstation for aarch64 (QEMU), then
`podman save | ssh … podman load`. No registry, no network dependency, and the
Pi spends no CPU on building. After publication on GHCR the image is pulled by
digest, as a deliberate step.

## D11. PWM frequency and lowest duty — approved 2026-12-30

Measured: at 10 kHz the process uses 27 % of one core and the fan does not
cool at 20 to 36 % duty; at 100 Hz it uses 0.8 % and the cooling follows the
duty.

- The default of `--pwm-freq` stays 10000 for backward compatibility; the
  Quadlet and the README use **100 Hz** for the official Case Fan.
- The fan starts from standstill at 40 %; below that is unknown. The Quadlet
  uses `--fan-low=40`. A start-up kick is added as an option that is off by
  default, so the script's behaviour does not change for other fans.

## D12. Metrics on the target Pi — approved 2026-12-30

The `--node-exporter` option stays. The target Pi has no node-exporter and no
`/var/lib/node_exporter`, so the option is left off there.

## D13. Deployment through Materia — fixed, changed 2026-12-30

The owner decided on 2026-12-30 that the real deployment on the Pi (Quadlet,
rolled out by Materia) goes through the `raspberry-fedora-piaware`
repository. This replaces the earlier plan of an install and uninstall
script in this repository.

Consequences:

- This repository delivers the image on GHCR and an example Quadlet
  (`raspberryfan.container`) for other users.
- The PiAware repository gets a component with its own Quadlet, with the
  image pinned by digest as its rules require. That needs a published image
  first, so publication (phase 4) comes before the service test on the Pi
  (phase 3).
- Tests before publication run in temporary containers from an image loaded
  with `podman save | podman load` (D10).

## D14. Publication — fixed

The image is published on GHCR by a workflow that runs on a tag, after lint
and tests. Pushing, tagging and publishing happen only after the owner's
approval.
