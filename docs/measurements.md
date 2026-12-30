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
