#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
	echo "usage: aonohako-blood-compile PROJECT_DIR TARGET" >&2
	exit 2
fi

# Blood finds the package from the working directory and refuses a cache inside
# it, so the project lives beside the workspace cache and the build starts there.
cd -- "$1"

# Never dispatch to or download another toolchain. The default CPU target
# needs AVX2, which the machine that runs the artifact may not have.
export BLOOD_TOOLCHAIN=local BLOOD_CPU=generic
exec blood build --release -o "$2"
