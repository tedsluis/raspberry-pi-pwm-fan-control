# Measurements on the Pi (phase 1)

Date: 2026-12-30, 21:13 to 22:30. Raspberry Pi 4B, Fedora 45, kernel
7.3.11, official Case Fan on pins 4 (5 V), 6 (GND) and 12 (GPIO 18), normal
PiAware load (load average about 1.0 on four cores).

## Method

The fan is in the attic and cannot be seen or heard, and it has no tachometer
lead. Each state was therefore held for 200 or 240 seconds and judged by the
CPU temperature: the mean of the last 60 seconds ("settled"). The steps were
run with `tools/pwm_probe.py` in a temporary container
(`podman run --rm --device=/dev/gpiochip0`), using the image built from
`Containerfile`. Nothing was installed on the host; the test image was
removed afterwards.

Limits of this method: the difference between "fan off" and "fan full" is
only 5 to 6 °C at this load, single readings vary by about 1 °C, 200 seconds
is not always enough to settle, and the room cooled during the evening (full
speed gave 38.4 °C at 21:20 and 37.2 °C at 22:15). Compare steps within one
run, not across runs. Differences below 1 °C mean nothing.

## 1. Access and ABI

- The container opens `/dev/gpiochip0` and claims line 18 with SELinux
  enforcing and labels enabled. No AVC denial. The boolean
  `container_use_devices` is on on this Pi.
- `tx_pwm` works on kernel 7.3.11 (GPIO character device ABI v2).
- lgpio 0.2.2.0 rejects `tx_pwm` with frequency 0 (`bad PWM micros`),
  although the documentation gives 0 as "off".

## 2. Line states (240 s per step)

| Step | Start | Settled | Conclusion |
|---|---|---|---|
| line low | 40.4 | 43.2 | fan off |
| line high | 43.8 | 38.4 | fan on, full |
| line low | 38.0 | 42.9 | fan off |
| released (default pull-down) | 42.8 | 44.4 | fan stays **off** |

Before any test, with the line never driven, the fan ran at full speed
(confirmed by the owner; 38.5 to 40.4 °C). After a low level it stays off
when the line is released, although the pin is an input again and reads
high. The released state with the default pull-down is therefore **not
defined**: the fan keeps its last state.

With the internal pull-up enabled when claiming the line (200 s per step):

| Step | Start | Settled | Conclusion |
|---|---|---|---|
| line low, pull-up configured | 45.8 | 44.9 | fan off |
| released, pull-up stays | 45.8 | 39.6 | fan **on** |

The pull-up stays configured after the line is released and after the
process has gone (`pinconf-pins`: `input bias pull up`). It was also the
state after a container was killed with SIGKILL in the middle of a PWM
signal: the temperature fell to 40.4 °C within a minute.

Not measured: the state after a reboot, when the pin has its default
pull-down again and the service has not started yet.

## 3. Unchanged `fan.py --verbose`

Ran for 240 s with its defaults (10 kHz, `MIN_TEMP` 40, `FAN_LOW` 20).

- The script works: it claims the line and sets duties of 20 to 36 %.
- The temperature rose from 40 to about 44 °C, which is the level of a
  stopped fan. At these duties and 10 kHz the fan does not cool.
- CPU use: 26.6 % of one core (`podman stats`).
- `podman stop` had to fall back to SIGKILL: the script does not react to
  SIGTERM.

## 4. Frequency (30 % duty unless noted, 200 s per step)

| Step | Settled | CPU of the process, % of one core |
|---|---|---|
| 10000 Hz, 30 % | 44.2 | 27.4 |
| 1000 Hz, 30 % | 43.0 | 4.7 |
| 100 Hz, 30 % | 43.0 | 0.8 |
| 25 Hz, 30 % | 42.3 | 0.4 |
| 10000 Hz, 60 % | 41.0 | 27.1 |

The fan reacts to PWM at every frequency tried. 10 kHz costs a quarter of a
core and cools worse at a low duty. Between 1000, 100 and 25 Hz the
temperatures do not differ enough to rank them; the CPU cost does.

## 5. Duty at 100 Hz (200 s per step, one run)

| Step | Settled | CPU, % of one core |
|---|---|---|
| 20 % | 42.6 | 0.7 |
| 40 % | 41.4 | 0.8 |
| 60 % | 39.8 | 0.8 |
| 80 % | 38.2 | 0.7 |
| line high (100 %) | 37.2 | 0.5 |
| line low (0 %) | 41.9 (still rising) | 0.5 |
| 40 %, from standstill | 41.2 | 0.8 |
| 50 Hz, 40 % | 41.1 | 0.5 |

Cooling rises steadily with the duty, so the fan is controllable at 100 Hz.
At 40 % it starts from standstill: the temperature matches the 40 % step
that started from a running fan. Whether it starts from standstill below
40 % is **not** established; 20 % was only tried on a running fan, and its
result is within the noise of "off".

## 6. Answers to the phase 1 questions

| Question | Answer |
|---|---|
| Does the fan react to the unchanged script? | The script runs and drives the line, but at 10 kHz and 20 to 36 % the fan does not cool. |
| Fan at 0 % | Off. |
| Fan at 100 % | On, full speed. |
| Fan with a released line | Undefined with the default pull-down (keeps its last state); on with the pull-up configured. |
| Usable frequencies | 25 to 1000 Hz work; 10 kHz only at a high duty. |
| Start-up duty | Starts at 40 % and 100 Hz. Below 40 % unknown. |
| CPU use | 10 kHz: 27 %; 1 kHz: 4.7 %; 100 Hz: 0.8 %; 25 Hz: 0.4 % of one core. |

## 7. The rewritten script on the Pi (phase 2 and 3)

Date: 2026-12-30, 22:50 to 23:20, same method. `fan.py` 2.0.0 at 100 Hz in
a temporary container. The room had cooled further, so the levels are lower
than in the earlier runs.

| Case | Result |
|---|---|
| Constant 40 % | settled at 39.2 °C; 0.9 % of one core, 10 MB memory |
| `podman stop` (SIGTERM) | stopped in 0.7 s, exit status 0, log `received SIGTERM`, `stopped; fan at 100 %`; pin is an input with pull-up, reads high; 37.3 °C afterwards (fan on) |
| SIGKILL in the middle of PWM | exit status 137; pin is an input with pull-up, reads high; 37.2 °C afterwards (fan on) |
| Fan off (`--min-temp=80`) | 41.3 °C and rising |
| Unreadable temperature (`--temp-file=/nonexistent`) | one error line, duty 100 %; 38.4 °C and falling (fan on) |
| Normal settings (40 to 60 °C, `--fan-low=40`, 5 s) | 0.8 % of one core; the fan switched off at 38.0 °C and on again at 40.9 °C, 41 readings: 12 at 0 %, 22 at 40 %, 7 at 43 % |
| Hardened container (`--read-only --cap-drop=all --security-opt=no-new-privileges --network=none`) | works; no effective capabilities; SELinux `container_t`, no denials |

At this load and room temperature the Pi sits right at `--min-temp=40`, so
the fan switches on and off every few minutes. The hysteresis of 2 °C keeps
that from happening every reading.

The container runs as root inside its own namespaces because
`/dev/gpiochip0` is `root:root` with mode `0600`. A non-root user would need
a udev rule on the host; that is not done.

## 8. The service rolled out by Materia (2026-12-31)

Image `ghcr.io/tedsluis/raspberry-pi-pwm-fan-control:2.0.0` by digest,
Quadlet from the component `fan` in `raspberry-fedora-piaware`. SELinux
enforcing, no AVC denials. Container: no capabilities, read-only root, no
network, `container_t`, only `/dev/gpiochip0`.

| Case | Result |
|---|---|
| First start by Materia (04:32 CET) | Image pulled, unit active, `fan off at 37.0 degrees` |
| `podman kill --signal KILL` | Exit 137, pull-up still on pin 18, unit active again within 14 s (`NRestarts=1`) |
| `systemctl stop` | 0.67 s, `received SIGTERM`, `stopped; fan at 100 %`, result `success` |
| Stopped for 2.5 minutes | Temperature fell from 38.9 to 35.0 degrees: the fan runs |
| `systemctl start` | Active, `fan off at 37.0 degrees` |

The four ADS-B containers stayed up and healthy throughout; no failed units.

## 9. Reboot test (2026-12-31, 04:44 CET)

`systemctl reboot`; ssh answered again about 70 s later.

| What | Result |
|---|---|
| Boot time | 29.8 s (kernel 1.2, initrd 7.4, userspace 21.2) |
| `raspberryfan.service` | Starting at 17.7 s, started at 19.9 s, script running at 21.0 s; `NRestarts=0` |
| Pin 18 after the start | `input bias pull up, pin output` |
| Temperature at first ssh login | 43.3 degrees, 45.8 a minute later while the ADS-B containers started (load 3.2) |
| Next four minutes | Level of pin 18 high in 15 to 22 of 40 samples (PWM at 40 %); temperature fell to 39.4 to 40.4 degrees |
| Container CPU | 0.9 % of one core |
| Other | Four ADS-B containers up, no failed units, no AVC denials, SELinux enforcing |

Not measured: what the fan does in the first 20 seconds, before the script
claims the line. The line is then at the reset default (pull-down). With a
start this early it has no visible effect on the temperature.

## 10. Load test (2026-12-31, 04:56 to 05:06 CET)

Ten minutes with four busy Python processes (one per core) in a temporary
container from the fan image, without network. `stress-ng` was not used: it
would have needed another image or a package on the Pi. The CPU ran at
1800 MHz the whole time; the ADS-B containers kept running next to it. A
reading every 15 seconds; the test would have stopped at 75 degrees.

| Phase | Temperature |
|---|---|
| Idle before the test (fan off or at 40 %) | 38.9 to 40.4 |
| After 1 minute of load | 59.4 |
| After 2 minutes | 62.3 |
| Minutes 4 to 10 (fan at 100 %, above `--max-temp=60`) | 64.7 to 66.7, mean about 65.6 |
| Peak | 66.7 |
| 1 minute after the load stopped | 45.2 |
| 3 minutes after | about 40 |

For comparison: idle without a running fan the Pi was at 43.3 to 46.3
degrees (`docs/analyse.md`). The same load without a fan was not measured:
it would have taken the Pi to its throttling temperature.

No restart of the fan service, no failed units, no under-voltage message,
the four ADS-B containers healthy afterwards.

## 11. 24-hour run (2026-12-31 08:17 to 2027-01-01 10:08 CET, 25.9 hours)

Version 2.0.1 as rolled out by Materia, normal PiAware load, no test load.

| What | Result |
|---|---|
| Service | Active the whole time, `NRestarts=0`, start time unchanged |
| Errors and warnings in the journal | None (and no lgpio warning) |
| CPU time of the unit | 589 s in 25.9 hours: 0.63 % of one core |
| Memory | 16 MB (peak 73 MB, during the image pull) |
| Fan transitions | 674 times on and 674 times off: about 26 per hour, every hour alike (12 to 35) |
| Temperature at "fan on" | 40.4 to 42.4 degrees; at "fan off" 38.0 |
| Temperature alerts (80 degrees), under-voltage, throttling | None |
| SELinux denials | None |
| ADS-B containers | All four up and healthy the whole time |

The fan switches on and off about every 2.3 minutes: at idle the Pi sits
just around `--min-temp=40`. With the fan at 40 % it cools to 38 degrees in
about a minute, without the fan it is back above 40 about a minute later.
Nothing fails, but it is a lot of starts for a fan. A wider hysteresis
(for example `--hysteresis=5`, off below 35 degrees) would probably keep the
fan running at 40 % all the time; a higher `--min-temp` (for example 45)
would keep it off most of the time at idle. Not changed: the owner decides.

