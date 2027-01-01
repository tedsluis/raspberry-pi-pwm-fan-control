#!/bin/sh
# Print the notes of a GitHub release: the section of CHANGELOG.md for the
# version, followed by the reference of the container image.
#
# Usage: .github/release-notes.sh VERSION DIGEST [CHANGELOG]
set -eu

version="$1"
digest="$2"
changelog="${3:-CHANGELOG.md}"
image="ghcr.io/tedsluis/raspberry-pi-pwm-fan-control"

# GitHub shows a line break for every newline in the notes, so the wrapped
# lines of a paragraph or list item are joined.
notes="$(awk -v version="$version" '
    function flush() { if (text != "") print text; text = "" }
    /^## / { flush(); found = ($2 == version); next }
    !found { next }
    /^[[:space:]]*$/ { flush(); if (started) blank = 1; next }
    {
        if (blank) print ""
        blank = 0; started = 1
        if ($0 ~ /^[[:space:]]*([-*] |[0-9]+\. |#)/) { flush(); text = $0; next }
        line = $0; sub(/^[[:space:]]+/, "", line)
        text = (text == "") ? $0 : text " " line
    }
    END { flush() }
' "$changelog")"

if [ -z "$(printf '%s' "$notes" | tr -d '[:space:]')" ]; then
    echo "no section for $version in $changelog" >&2
    exit 1
fi
case "$digest" in
    sha256:????????????????????????????????????????????????????????????????) ;;
    *) echo "not a sha256 digest: $digest" >&2; exit 1 ;;
esac

printf '%s\n' "$notes"

cat <<EOF

## Container image

\`\`\`
$image:$version@$digest
\`\`\`

For aarch64 (64-bit) only. All versions are on the
[package page](https://github.com/tedsluis/raspberry-pi-pwm-fan-control/pkgs/container/raspberry-pi-pwm-fan-control).
EOF
