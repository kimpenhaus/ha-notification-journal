#!/bin/sh
# Renders the screenshots of the README and the user docs, and the repository's social preview, from made-up data in
# headless Chromium; needs Docker and a built panel. Names given (`render.sh send statistics`) render only the pictures
# whose names start with them; the pictures are listed in shots.mjs.
set -eu
cd "$(dirname "$0")/../.."
test -s custom_components/notification_journal/frontend/panel.js || { echo "build the panel first" >&2; exit 1; }
mkdir -p docs/screenshots
# The image and the Playwright installed in it must be the same version; Renovate updates it from the image's tags.
playwright=1.66.0
docker run --rm --log-driver none --ipc=host -e PICTURES="$*" -e PLAYWRIGHT="${playwright}" \
  -v "$PWD/scripts/screenshots:/src:ro" \
  -v "$PWD/custom_components/notification_journal/frontend/panel.js:/src-panel/panel.js:ro" \
  -v "$PWD/custom_components/notification_journal/brand/icon@2x.png:/src-brand/icon.png:ro" \
  -v "$PWD/docs/screenshots:/work/out" \
  "mcr.microsoft.com/playwright:v${playwright}-noble" \
  sh -c 'cd /work && cp /src/*.html /src/*.js /src/*.mjs /src/*.jpg /src-panel/panel.js /src-brand/icon.png . && npm i -s --no-audit --no-fund "playwright@${PLAYWRIGHT}" sharp@0.34.5 >/dev/null && node render.mjs'
