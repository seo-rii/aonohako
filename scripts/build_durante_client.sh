#!/bin/sh
set -eu

if [ "$#" -ne 3 ]; then
  echo 'usage: build_durante_client.sh VERIFIED_VENDOR SDK BUILD_DIRECTORY' >&2
  exit 2
fi
vendor=$1
sdk=$2
build=$3
# This entry point always compiles the client whose identity it records.
# Historical v7 installations have no source marker.
commit=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["commit"])' "$vendor/UPSTREAM.json")
check_boundary=false
case "$commit" in
  41743068ef9070b6e04195bf7822c5ee513660ff) mark_source=false ;;
  614761c18d4735f00e93667c74c099cfdb2800c7|27954247e094e682a7cf47504ff13682f970469a|191858a02666c1406b871e4974b9072b2c91bb34|74d9188f9fd86c75f079277e6e5278b379a0a1d7|b43685c76b94a365886031359b032899b009cd1b|6b4d74f248235f8f616aa5b8e151ca0db5a029de|15d41bd3aebf155174dc8a94175871ea7726f61f|9cdb2c3155a4dc311f546da4d97bc26c97b726ed) mark_source=true ;;
  5d64073ea5b93b946d93f528f6c0e0e454d5f05c|cd71462ab02c2a8e50475dce5c98bd3a624fe526) mark_source=true; check_boundary=true ;;
  *) echo 'unexpected Durante source commit' >&2; exit 1 ;;
esac
cmake -S "$vendor/client" -B "$build" -DCMAKE_BUILD_TYPE=Release -DDynamoRIO_DIR="$sdk/cmake"
cmake --build "$build" --clean-first --target durante -j2
if [ "$mark_source" = true ]; then
  printf %s "$commit" > "$build/durante.source"
  objcopy --remove-section .durante.source --add-section ".durante.source=$build/durante.source" \
    --set-section-flags .durante.source=readonly "$build/libdurante.so"
fi

# The live callback saves only general registers. Check the built code,
# including compiler-generated calls, before installing this client.
if [ "$check_boundary" = true ]; then
  DURANTE_TEST_CLIENT="$build/libdurante.so" python3 -I -B "$vendor/tests/test_boundary_callback.py"
fi
