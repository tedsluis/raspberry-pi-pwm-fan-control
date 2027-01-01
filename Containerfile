# Fan control for the Raspberry Pi: fan.py with the lgpio module.
# Build for the Pi:  podman build --platform linux/arm64 --tag raspberry-pi-pwm-fan-control .
#
# The base image is pinned by digest (python:3.12-slim, multi-arch index).
# lgpio has prebuilt wheels up to CPython 3.12 only, see docs/decisions.md.
FROM docker.io/library/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

LABEL org.opencontainers.image.title="raspberry-pi-pwm-fan-control" \
      org.opencontainers.image.description="Fan control for the Raspberry Pi with software PWM, based on the CPU temperature" \
      org.opencontainers.image.source="https://github.com/tedsluis/raspberry-pi-pwm-fan-control" \
      org.opencontainers.image.licenses="GPL-3.0-only"

# The root file system may be read-only, and logs must not sit in a buffer.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt /tmp/requirements.txt

# /usr/bin/python3 keeps the command line of earlier versions working:
#   /usr/bin/python3 /src/fan.py ...
# pip is removed afterwards: nothing is installed at run time.
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
        --require-hashes --only-binary=:all: -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && ln -s /usr/local/bin/python3 /usr/bin/python3 \
    && mkdir -p /src /var/lib/node_exporter \
    && python3 -c "import lgpio" \
    && pip uninstall --yes --disable-pip-version-check --root-user-action=ignore pip

COPY LICENSE /usr/share/licenses/raspberry-pi-pwm-fan-control/LICENSE
COPY fan.py /src/fan.py

CMD ["/usr/bin/python3", "/src/fan.py"]
