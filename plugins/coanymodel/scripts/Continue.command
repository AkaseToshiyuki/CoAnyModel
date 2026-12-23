#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec /usr/bin/python3 -I -B resume_external.py
