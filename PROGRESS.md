# Progress

Working log for the modernisation of this repository. Read this first in
every session. The assignment itself is in the owner's prompt; decisions are
in [`docs/decisions.md`](docs/decisions.md), evidence in
[`docs/analyse.md`](docs/analyse.md).

Everything up to version 2.0.2 is merged in `main`; work goes through pull
requests.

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

## Phase 1: minimal working on Fedora 45 — done, approved 2026-12-30

`Containerfile` on `python:3.12-slim` with the lgpio wheel; measurements in
`docs/measurements.md`. D7 and D11 approved. The owner also said: continue
after each phase without stopping, and deploy through the PiAware repository
(D13).

## Phase 2: the script — done

`fan.py` 2.0.0 rewritten; 64 tests against a fake lgpio, 99 % coverage, ruff
clean. Verified on the Pi (section 7 of `docs/measurements.md`): clean stop
in 0.7 s with exit status 0, fan on after SIGTERM, after SIGKILL and with an
unreadable temperature; 0.8 % of one core at 100 Hz.

Robustness findings and their tests:

| Finding | Test |
|---|---|
| 3 chip 0 hard-coded | `test_chip_is_found_by_label`, `test_chip_falls_back_to_0`, `test_chip_can_be_forced` |
| 4 signals and errors | `test_signal_stops_cleanly_at_full_speed`, `test_gpio_error_in_the_loop_sets_full_speed_and_fails`, `test_unreadable_temperature_means_full_speed` |
| 5 hysteresis | `test_hysteresis_keeps_a_running_fan_at_fan_low`, `test_loop_does_not_toggle_around_min_temp` |
| 6 temperature with `open()` | `test_read_temperature*` |
| 7 options | `test_invalid_options_exit_with_status_2`, `test_help_names_the_real_default`, `test_old_*_command_line` |
| 8 metrics | `test_metrics_are_replaced_atomically`, `test_metrics_written_by_the_loop_have_the_real_temperature` |
| 9 PWM every cycle | `test_pwm_is_set_only_on_change` |
| A1 division by zero | `test_invalid_options_exit_with_status_2` |
| A2 handle never closed | `test_stop_sets_full_speed_and_releases` |

SIGKILL cannot be tested without hardware; it was measured on the Pi.

## Phase 3: service and test on the Pi — done

Done (2026-12-31):

- `raspberryfan.container` (Quadlet) replaces `raspberryfan.service`.
- Component `fan` in `raspberry-fedora-piaware` (pull request #29 there),
  image `2.0.0` pinned by digest, only on the host
  `raspberry-fedora-piaware`. Materia rolled it out at 04:32 CET.
- On the real service: killed container restarted by systemd, clean stop in
  0.7 s, fan at full speed while stopped. See `docs/measurements.md`,
  section 8.
- Reboot test (approved by the owner): service active 20 s after the kernel
  started, pull-up set, fan controlled. See `docs/measurements.md`,
  section 9.

- Load test (approved by the owner): ten minutes with four busy cores,
  plateau 65 to 66 degrees, peak 66.7, back at 40 within three minutes. See
  `docs/measurements.md`, section 10.

To do: after the 24-hour run, record its result in `docs/STATUS.md` of
`raspberry-fedora-piaware`.

## Phase 4: hardening and packaging — done

Read-only root, no capabilities, no new privileges, no network;
`.github/workflows/ci.yml` (lint, tests, arm64 build and smoke test,
publication on a `v*` tag); `renovate.json`. Image 159 MB (was 926 MB).
Non-root is not possible without a udev rule on the host
(`/dev/gpiochip0` is `root:root 0600`).

Pull request #6 merged, tag `v2.0.0`, image published on GHCR as
`ghcr.io/tedsluis/raspberry-pi-pwm-fan-control:2.0.0`
(`sha256:771b6dad3fce76fd0d0961521835d577c6d4591875bd3adba4137bc341e10220`),
public. Pull requests #4 and #5 and issue #3 closed with an explanation.

Open: Renovate needs access to this repository (GitHub app settings, owner).

## Phase 5: documentation and handover — done

Done: `README.md` rewritten, `CHANGELOG.md` (2.0.0 and 2.0.1, both
2026-12-31), handover given to the owner on 2026-12-31.

Version 2.0.1 fixes two small things found during the rollout: lgpio's
`xCreatePipe ... Read-only file system` warning at every start (`LG_WD` now
points at the temporary directory) and the missing log line when the service
starts above `--min-temp` (the first reading is logged with its fan speed).
Pull request #11, tag `v2.0.1`, image
`sha256:73a814dc6ab790812cdcc5630f56b520320c3893124d45bfa0aabb0869c993ea`.
Rolled out by Materia on 2026-12-31 at 08:17 CET (pull request #31 in
`raspberry-fedora-piaware`); both fixes were seen in the journal:
`first reading 43.3 degrees: fan at 49 %`, and no lgpio warning.

## Review of 2027-01-01 — done

An independent audit of 2.0.1 (report in `local/`, not in Git) gave 17
findings, none critical or high. Checked and weighed on 2027-01-01; the owner
chose best effort for failing safe and this order:

1. **Version 2.0.2 — done.** The fixes: a signal handler that could hang, no
   kick at the first reading, `--fan-high` not reached at a fractional
   `--max-temp`, a success line after a refused 100 %, a missing
   first-reading line, a chip handle left open, a predictable temporary
   metrics file. Pull request #15, tag `v2.0.2`, image
   `sha256:9a2a854c427b337866e4d81f7514e9575eaeb986749223e9e4a813837a9aec6c`.
   80 tests.
2. **Documentation — done.** README: failing safe is best effort and what it
   does not cover, no advice for Noctua fans, 64-bit only, the Quadlet from
   the version tag, metrics and non-root conditions. Image: licence text,
   `version` and `revision` labels, pip removed.
3. **Version 2.1.0 — done.** An unknown chip label is refused unless
   `--gpio-chip` is given, `Restart=always` in the Quadlet, a status line
   every hour (`--status-time`). 84 tests.
4. **Rollout — done.** Pull request #37 in `raspberry-fedora-piaware`:
   image 2.1.0
   (`sha256:6e6fe0f53958bf0f3c8aceb663f74ff026a0d163f23a601e8dd77ccc87e8085e`)
   and `Restart=always`. Materia rolled it out on 2027-01-01 at 18:31 CET.
   Seen on the Pi: the chip line at 18:31:09.7 and `first reading 40.4
   degrees: fan at 53.3 %` two seconds later, so the kick at the first
   reading works and the duty is rounded. `podman stop raspberryfan`:
   `received SIGTERM`, `stopped; fan at 100 %` within 0.2 s, exit status 0,
   and systemd started the service again after 5 s (that left it off with
   `on-failure`). Four minutes later 38.5 degrees, the four ADS-B containers
   healthy, no SELinux denial.

Decided against by the owner: a watchdog, an SBOM and image signing, a
32-bit image, hardware PWM and measurements with an oscilloscope or
tachometer.

The MIT notice of DriftKingTW: added as `LICENSES/MIT-DriftKingTW.txt`
(2027-01-01). The current `fan.py` shares no code with that script, but the
first commits of this repository were derived from it, before it had a
licence; the MIT licence of 2021-02-04 is what permits that copy. The image
holds only the current `fan.py` and is unchanged.

After the review, also on 2027-01-01:

- **GitHub releases.** Every version tag now has a release with its section
  of `CHANGELOG.md` and the image reference with its digest; a `release`
  job in the CI workflow makes it (`.github/release-notes.sh`). The
  releases of 2.0.0 to 2.1.0 were made by hand with the same script.
- **README checked line by line against the code** (pull request #21):
  troubleshooting, the example output and the metrics example were wrong
  or out of date.
- **Version 2.1.1** (pull request #22, tag `v2.1.1`, image
  `sha256:2b2860fa263b37467cf81981d98edcb368b2a8c25cc7589462dffedb73b2af05`).
  The message at a start without a usable GPIO chip tells three cases
  apart: no device, a device that cannot be opened, a chip with another
  label. Rolled out with pull request #38 in `raspberry-fedora-piaware`;
  Materia restarted the service at 23:31 CET: `fan.py 2.1.1`, chip 0
  (`pinctrl-bcm2711`), first reading 39.4 degrees at 51 % two seconds
  later, no error, no SELinux denial, ADS-B containers untouched. On the
  Pi a one-off container without a device said `no GPIO device
  (/dev/gpiochip*) found`, and one with `/dev/gpiochip1` said `chip 1 is
  'raspberrypi-exp-gpio'`. The case of a device that cannot be opened was
  seen only with a local build and a device node that is no GPIO chip.
- **Branches.** `modernize-fedora45` is deleted here, and seven local
  branches of merged pull requests in `raspberry-fedora-piaware`.

## To do in a later session

1. **24-hour run: done** (2027-01-01). 25.9 hours without a restart, error
   or denial, 0.63 % of one core, ADS-B containers untouched. See
   `docs/measurements.md`, section 11.
2. **Fan keeps running: check after a day.** On 2027-01-01 the owner chose
   a fan that never stops: `minTemp` 30, `fanLow` 30, `--kick-time=2`
   (`components/fan` in `raspberry-fedora-piaware`, rolled out at 11:45
   CET). First 15 minutes: no `fan off` line, 36.5 to 40.9 degrees, mean
   38.3 (it was around 40 with the old settings), duty about 50 %, 0.9 % of
   one core. The planned hour of watching was cut short. Still to check:
   `journalctl -u raspberryfan.service --since "2027-01-01 11:45" | grep -c
   "fan off"` stays 0 over a day, and where the temperature settles.
   Since 2.1.0 a `status:` line every hour shows the temperature and the
   duty, so the same check can also count those lines: 24 per day. The
   rollout of 2.1.1 restarted the service at 23:31 CET on 2027-01-01, so
   count from there. Until then: no `fan off` line since 11:45.
3. **Old images on the Pi.** The images 2.0.0, 2.0.1 and 2.1.0 are still
   in Podman storage and unused. Remove them with `podman rmi` by digest,
   or leave 2.1.0 (`sha256:6e6fe0f5...`): it is the image to go back to.
4. **Renovate.** The app has access (Dependency Dashboard, issue #9). Check
   that its first pull requests here are sensible, and that in
   `raspberry-fedora-piaware` an update of the fan image arrives without
   automerge.
5. **Not measured.** What the fan does in the first 20 seconds after a cold
   start, before the script claims the line; and whether the fan starts
   from standstill below 40 % duty. Neither blocks anything.
6. **Optional.** Non-root in the container needs a udev rule on the host
   for `/dev/gpiochip0`; that is a change to `ansible/host.yml` in
   `raspberry-fedora-piaware` and needs the owner's approval.

## State of the Pi

`raspberryfan.service` runs image 2.1.1 from `/etc/containers/systemd/fan/`,
managed by Materia, with `Restart=always`. The test image `localhost/fan-p3` is removed. Nothing
else on the Pi was changed: no packages, no device tree, no other services.
Roll back to 2.1.0: revert pull request #38 in `raspberry-fedora-piaware`
(and #37 as well for 2.0.1 with `Restart=on-failure`).
Remove the fan control: take `"fan"` out of the host in its `MANIFEST.toml`
(pull request); with the service gone the pull-up keeps the fan at full
speed until the next reboot.
