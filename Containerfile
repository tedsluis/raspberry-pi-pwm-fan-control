# Fan control for the Raspberry Pi: fan.py with the lgpio module.
# Build for the Pi:  podman build --platform linux/arm64 --tag raspberry-pi-pwm-fan-control .
#
# The base image is pinned by digest (python:3.12-slim, multi-arch index).
# lgpio has prebuilt wheels up to CPython 3.12 only, see docs/decisions.md.
FROM docker.io/library/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

COPY requirements.txt /tmp/requirements.txt

# /usr/bin/python3 keeps the command line of earlier versions working:
#   /usr/bin/python3 /src/fan.py ...
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
        --require-hashes --only-binary=:all: -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && ln -s /usr/local/bin/python3 /usr/bin/python3 \
    && mkdir -p /src /var/lib/node_exporter \
    && python3 -c "import lgpio"

COPY fan.py /src/fan.py

CMD ["/usr/bin/python3", "/src/fan.py"]
