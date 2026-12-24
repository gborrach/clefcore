#!/bin/sh
# Download the MusicXML 4.0 schema for the separate XSD tests (the package itself never
# validates against XSD). Source: the W3C Music Notation Community Group's official
# repository, tag v4.0. The files stay out of git (tests/schema/ is ignored).
set -eu
dir="$(dirname "$0")/../tests/schema"
mkdir -p "$dir"
base=https://raw.githubusercontent.com/w3c/musicxml/v4.0/schema
cd "$dir"
verify() {
    shasum -a 256 -c <<'SUMS'
deddcc2f51e856de21397bbe25e2cf304ca9e3253b0d25dcc6349c390bc22fa6  container.xsd
bfe37ed25a9ec00e6f2591d53df260b84efe12aed209ba3ac0a76f9287665a99  musicxml.xsd
6e601f8eeb41618b50e4c7f944dff754e57ea43b602755470dda24c9c2f6df92  xlink.xsd
616a3077df5cfc954ac74a75abe9697b95eef7a85dbe09367d995a483e840eb5  xml.xsd
SUMS
}
if verify >/dev/null 2>&1; then
    echo "the schema is here already, and is the right one"
    exit 0
fi
# --retry waits longer each time, for the answers that pass, such as 429 (too many requests) and 503
for f in musicxml.xsd xlink.xsd xml.xsd container.xsd; do
    curl -sSfL --retry 6 -o "$f" "$base/$f"
done
verify
