#!/bin/bash
set -euo pipefail
umask 077
cd /trial
mkdir -m 0700 /trial/probes
mv /trial/panel.tar.gz /trial/probes/panel.tar.gz
mkdir -m 700 /trial/out
mkdir -p /var/aono-clock-work
chmod 0755 /trial/aonohako
mount -t tmpfs -o size=256m,nr_inodes=1048576,mode=0755 tmpfs /var/aono-clock-work
export PATH="$(/usr/bin/python3 -c 'import json; print(next(v[5:] for v in json.load(open("/trial/oci-config.json"))["config"]["Env"] if v.startswith("PATH=")))')"
unset K_SERVICE K_CONFIGURATION K_REVISION PYPY_GC_NURSERY AONOHAKO_NATIVE_CPU_PROFILE
exec /usr/bin/python3 -B /trial/gce_guest.py
