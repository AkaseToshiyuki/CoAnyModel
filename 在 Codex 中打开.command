#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec /usr/bin/python3 -I -B plugins/coanymodel/scripts/open_panel.py
