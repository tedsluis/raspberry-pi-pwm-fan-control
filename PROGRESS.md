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

## Phase 3: service and test on the Pi — partly done, blocked on publication

Done: `raspberryfan.container` (Quadlet) replaces `raspberryfan.service`;
the hardened settings were tested on the Pi in a temporary container.

To do, after the image is published:

1. Component `fan` in `raspberry-fedora-piaware` (work in a git worktree
   from `origin/main`; that checkout is on another branch), image by digest,
   only on the host `raspberry-fedora-piaware`, not on the CI hosts. Follow
   that repository's `CLAUDE.md`: pull request to the protected `main`.
2. After Materia has rolled it out: show start, clean stop, restart after a
   killed container, and fail-safe in each case, with log output.
3. Reboot test: ask the owner. Check afterwards: unit active, fan state
   between boot and service start (temperature), pull-up configured.
4. Load test of ten minutes with `stress-ng` in a container; the owner picks
   the moment.

## Phase 4: hardening and packaging — prepared, waiting for approval to push

Done locally: read-only root, no capabilities, no new privileges, no
network; `.github/workflows/ci.yml` (lint, tests, arm64 build and smoke
test, publication on a `v*` tag); `renovate.json`. Image 159 MB (was 926 MB).
Non-root is not possible without a udev rule on the host
(`/dev/gpiochip0` is `root:root 0600`).

Waiting for the owner: approval to push the branch, run CI, merge, tag
`v2.0.0` and publish. The GHCR package must be public for the Pi to pull it;
the owner may have to set that in the package settings. Renovate needs
access to this repository (GitHub app settings).

## Phase 5: documentation and handover — partly done

Done: `README.md` rewritten, `CHANGELOG.md` added (version 2.0.0 proposed).
To do: 24-hour run after deployment (note the start time here), handover.

## State of the Pi

No fan service yet. Image `localhost/fan-p3` is loaded for tests (remove
when the published image is deployed). GPIO 18 is released with the pull-up
configured, so the fan runs at full speed until a reboot.
