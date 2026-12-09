#!/usr/bin/env sh
# Local / container entry point: forwards all five subcommands to app.py.
set -eu
exec python app.py "$@"
