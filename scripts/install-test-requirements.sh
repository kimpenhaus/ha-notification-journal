#!/bin/sh
# Installs the test tools. With `minimum`, the tests run against the oldest Home Assistant that `hacs.json` allows
# instead of the one `requirements-dev.txt` pins.
# The frontend integration needs the frontend wheel, which the test package does not bring;
# it is installed at the version the tested Home Assistant pins.
set -eu
# pytest-homeassistant-custom-component, which pytest-homeassistant replaced, has overlapping fixtures; an older environment may still hold it.
pip uninstall --disable-pip-version-check -q -y pytest-homeassistant-custom-component
requirements=requirements-dev.txt
if [ "${1:-}" = minimum ]; then
  requirements="$(mktemp)"
  trap 'rm -f "${requirements}"' EXIT
  grep -v '^pytest-homeassistant[^-]' requirements-dev.txt > "${requirements}"
  python -c 'import json; print("pytest-homeassistant==" + json.load(open("hacs.json"))["homeassistant"])' >> "${requirements}"
fi
pip install --no-cache-dir --disable-pip-version-check -q -r "${requirements}"
frontend="$(python -c 'import json, pathlib, homeassistant.components.frontend as f; print(json.loads((pathlib.Path(f.__file__).parent / "manifest.json").read_text())["requirements"][0])')"
pip install --no-cache-dir --disable-pip-version-check -q "${frontend}"
