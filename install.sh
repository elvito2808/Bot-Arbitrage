#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 022
exec /usr/bin/python3 -I deploy/install.py
