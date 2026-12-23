#!/bin/sh
exec python3 -X utf8 -I -B "$(dirname "$0")/plugins/coanymodel/scripts/resume_external.py" "$@"
