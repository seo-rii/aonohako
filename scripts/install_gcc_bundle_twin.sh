#!/usr/bin/env bash
# Install the native twin of a wasm-llvm browser GCC bundle.
#
# The browser bundle (@wasm-idle/gcc) runs GCC's cc1/cc1plus and binutils'
# as/ld as WebAssembly modules against a fixed x86_64-linux-gnu sysroot. This
# script builds the same compiler and binutils releases, from the sources the
# bundle itself locks, as native executables, and installs the bundle's own
# sysroot. Given the same argv and inputs the twin then writes the same bytes
# as the browser tools, so a server-side compile can reproduce a browser
# compile exactly. See docs/gcc-bundle-compile.md.
#
# Everything downloaded is pinned by SHA-256: the bundle archive and its
# manifest by this script's inputs, each source archive and patch by the
# bundle's sources.lock.json.
set -euo pipefail

bundle_url=${AONOHAKO_GCC_BUNDLE_URL:-https://raw.githubusercontent.com/seo-rii/wasm-llvm/ed4105b3aefc8fc0b0334973e295215ffbdc6340/test/fixtures/x86-cross/gcc.tar.xz}
bundle_sha256=${AONOHAKO_GCC_BUNDLE_SHA256:-68ac9fd2ba1cac7abe92e756edd40e78b8976f3afe828671037f4a315a722415}
manifest_sha256=${AONOHAKO_GCC_BUNDLE_MANIFEST_SHA256:-b241298ff39c2d8b9fa572062b5f4c21863f6ff7bbd2b6b61809c2e2748cc5f3}
# Optional directory of already downloaded archives, looked up by base name.
# Their SHA-256 is checked exactly like a download's.
archive_dir=${AONOHAKO_GCC_BUNDLE_ARCHIVE_DIR:-}
jobs=${AONOHAKO_GCC_BUNDLE_JOBS:-$(nproc)}

prefix=/opt/aonohako/gcc-bundle
sysroot=/sysroot
target=x86_64-linux-gnu
# The bundle's compiler was configured with this prefix. Nothing is installed
# there: the planner passes every search directory explicitly, and the
# compiled-in defaults must stay as absent here as they are in the browser.
configured_prefix=/opt/gcc-wasm

fail() {
  echo "install_gcc_bundle_twin: $*" >&2
  exit 1
}

[[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || fail "the twin toolchain requires a Linux x86-64 image"
[[ "${bundle_sha256}" =~ ^[0-9a-f]{64}$ && "${manifest_sha256}" =~ ^[0-9a-f]{64}$ ]] || fail "bundle and manifest SHA-256 must be 64 lowercase hex digits"
[[ "${jobs}" =~ ^[1-9][0-9]*$ ]] || fail "invalid job count: ${jobs}"
# GCC's configure reads target headers from the sysroot when it exists. The
# bundle's compiler was configured without one, so the twin must be as well;
# the sysroot is unpacked only after the tools are built.
[[ ! -e "${sysroot}" ]] || fail "${sysroot} already exists"
[[ ! -e "${prefix}" ]] || fail "${prefix} already exists"
[[ ! -e "${configured_prefix}" ]] || fail "${configured_prefix} must not exist"

# Install only the build tools that are missing. At the end, remove exactly
# the packages this added, dependencies included, and nothing that was here.
declare -A tool_packages=(
  [curl]=curl [jq]=jq [xz]=xz-utils [make]=make [m4]=m4 [patch]=patch [gcc]=gcc [g++]=g++
)
missing_packages=()
for tool in "${!tool_packages[@]}"; do
  command -v "${tool}" >/dev/null 2>&1 || missing_packages+=("${tool_packages[${tool}]}")
done
if [[ ! -e /etc/ssl/certs/ca-certificates.crt ]]; then
  missing_packages+=(ca-certificates)
fi
list_packages() {
  dpkg-query -W -f '${db:Status-Abbrev} ${binary:Package}\n' | awk '$1 == "ii" { print $2 }' | LC_ALL=C sort
}
added_packages=()
if (( ${#missing_packages[@]} )); then
  command -v apt-get >/dev/null 2>&1 || fail "missing build tools and no apt-get: ${missing_packages[*]}"
  packages_before=$(list_packages)
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing_packages[@]}"
  mapfile -t added_packages < <(LC_ALL=C comm -13 <(printf '%s\n' "${packages_before}") <(list_packages))
fi

work=$(mktemp -d /tmp/aonohako-gcc-bundle.XXXXXX)
cleanup() {
  rm -rf "${work}"
}
trap cleanup EXIT

# fetch URL SHA256 DESTINATION
fetch() {
  local url=$1 sha256=$2 destination=$3 name candidate
  name=$(basename "${url}")
  if [[ -n "${archive_dir}" && -f "${archive_dir}/${name}" ]]; then
    cp "${archive_dir}/${name}" "${destination}"
  else
    # Every archive is content-addressed, so the GNU mirror redirector is as
    # trustworthy as the primary host and avoids depending on one server.
    local candidates=("${url}")
    if [[ "${url}" == https://ftp.gnu.org/gnu/* ]]; then
      candidates+=("https://ftpmirror.gnu.org/gnu/${url#https://ftp.gnu.org/gnu/}")
    fi
    local fetched=false
    for candidate in "${candidates[@]}"; do
      if curl -fsSL --retry 5 --retry-delay 2 --retry-all-errors -o "${destination}" "${candidate}"; then
        fetched=true
        break
      fi
    done
    [[ "${fetched}" == true ]] || fail "download failed: ${url}"
  fi
  echo "${sha256}  ${destination}" | sha256sum -c - >/dev/null || fail "SHA-256 mismatch: ${url}"
}

bundle="${work}/bundle"
mkdir -p "${bundle}"
fetch "${bundle_url}" "${bundle_sha256}" "${work}/bundle.tar.xz"
tar -xJf "${work}/bundle.tar.xz" -C "${bundle}" --no-same-owner --no-same-permissions
manifest="${bundle}/gcc-toolchain.v1.json"
lock="${bundle}/sources.lock.json"
[[ -f "${manifest}" && -f "${lock}" && -f "${bundle}/sysroot.tar" ]] || fail "bundle is missing its manifest, source lock or sysroot"
echo "${manifest_sha256}  ${manifest}" | sha256sum -c - >/dev/null || fail "bundle manifest SHA-256 mismatch"

# The planner in internal/compile/gcc_bundle.go mirrors wasm-idle's plan for
# exactly this bundle shape. Refuse anything else instead of guessing.
jq -e --arg target "${target}" --arg sysroot "${sysroot}" '
  .schemaVersion == 1 and .kind == "gcc-x86_64-linux-gnu" and .target == $target and
  .linkMode == "static" and .sysrootPath == $sysroot and .compiler.family == "gcc" and
  (.compiler.version | test("^[0-9]+\\.[0-9]+\\.[0-9]+$")) and
  (.gccInstallation | startswith($sysroot + "/")) and (.resourceDir | startswith($sysroot + "/")) and
  (.cpuProfiles | index("x86-64") != null)
' "${manifest}" >/dev/null || fail "unsupported bundle manifest"
jq -e --arg target "${target}" '.schemaVersion == 1 and .target == $target' "${lock}" >/dev/null || fail "unsupported bundle source lock"
compiler_version=$(jq -r '.compiler.version' "${manifest}")
[[ "$(jq -r '.sources.gcc.version' "${lock}")" == "${compiler_version}" ]] || fail "manifest and source lock disagree on the GCC version"
echo "$(jq -r '.assets.sysroot.sha256' "${manifest}")  ${bundle}/sysroot.tar" | sha256sum -c - >/dev/null || fail "bundle sysroot SHA-256 mismatch"

# Fetch and unpack one locked source, applying the patches the lock lists.
# Prints the source directory.
prepare_source() {
  local key=$1 url sha256 directory archive patch_count index patch_path patch_sha256
  url=$(jq -er --arg key "${key}" '.sources[$key].url' "${lock}")
  sha256=$(jq -er --arg key "${key}" '.sources[$key].sha256' "${lock}")
  directory=$(jq -er --arg key "${key}" '.sources[$key].directory' "${lock}")
  [[ "${directory}" =~ ^[A-Za-z0-9][A-Za-z0-9._+-]*$ ]] || fail "invalid ${key} source directory"
  [[ "${sha256}" =~ ^[0-9a-f]{64}$ ]] || fail "invalid ${key} SHA-256"
  archive="${work}/$(basename "${url}")"
  fetch "${url}" "${sha256}" "${archive}"
  mkdir -p "${work}/src"
  tar -xf "${archive}" -C "${work}/src" --no-same-owner --no-same-permissions
  [[ -d "${work}/src/${directory}" ]] || fail "${key} archive did not contain ${directory}"
  patch_count=$(jq -r --arg key "${key}" '.sources[$key].patches // [] | length' "${lock}")
  for (( index = 0; index < patch_count; index++ )); do
    patch_path=$(jq -er --arg key "${key}" --argjson index "${index}" '.sources[$key].patches[$index].path' "${lock}")
    patch_sha256=$(jq -er --arg key "${key}" --argjson index "${index}" '.sources[$key].patches[$index].sha256' "${lock}")
    [[ "${patch_path}" =~ ^patches/[A-Za-z0-9][A-Za-z0-9._+-]*$ ]] || fail "invalid ${key} patch path"
    echo "${patch_sha256}  ${bundle}/${patch_path}" | sha256sum -c - >/dev/null || fail "${key} patch SHA-256 mismatch: ${patch_path}"
    patch -d "${work}/src/${directory}" -p1 --no-backup-if-mismatch < "${bundle}/${patch_path}" >&2
  done
  echo "${work}/src/${directory}"
}

binutils_source=$(prepare_source binutils)
gcc_source=$(prepare_source gcc)
gmp_source=$(prepare_source gmp)
mpfr_source=$(prepare_source mpfr)
mpc_source=$(prepare_source mpc)

# BFD accumulates symbol-name hashes in `unsigned long`: 32 bits in the
# bundle's wasm32 tools, 64 bits here. The hash value decides hash-table
# traversal order and with it the order of global symbols in the output
# symbol table, so an unmodified native ld writes a different .symtab for
# most C++ programs. Use the bundle's width. Fail when the source no longer
# has exactly this declaration rather than silently building a linker that
# only looks equivalent.
bfd_hash="${binutils_source}/bfd/hash.c"
[[ "$(sed -n '/^bfd_hash_hash (/,/^}/p' "${bfd_hash}" | grep -c '^  unsigned long hash;$')" == 1 ]] ||
  fail "bfd_hash_hash no longer declares 'unsigned long hash'; review the 32-bit hash change for this binutils release"
sed -i '/^bfd_hash_hash (/,/^}/ s/^  unsigned long hash;$/  unsigned int hash;/' "${bfd_hash}"
[[ "$(sed -n '/^bfd_hash_hash (/,/^}/p' "${bfd_hash}" | grep -c '^  unsigned int hash;$')" == 1 ]] ||
  fail "bfd_hash_hash 32-bit hash change did not apply"

build_triple=$(gcc -dumpmachine)
hostflags='-O2 -g0'

# Same configuration as wasm-llvm's producer/gcc-browser/build.sh, with this
# machine as the host instead of wasm32-emscripten.
mkdir -p "${work}/build/binutils"
(
  cd "${work}/build/binutils"
  "${binutils_source}/configure" --build="${build_triple}" --host="${build_triple}" --target="${target}" \
    --prefix="${configured_prefix}" --with-sysroot="${sysroot}" --enable-64-bit-bfd \
    --enable-ld=default --disable-gold --disable-gdb --disable-gdbserver --disable-sim \
    --disable-nls --disable-werror --disable-gprof --disable-gprofng --disable-plugins \
    --disable-shared --disable-debuginfod --without-zstd \
    CFLAGS="${hostflags}" CXXFLAGS="${hostflags}" MAKEINFO=true >configure.log 2>&1 ||
    { tail -n 40 configure.log >&2; fail "binutils configure failed"; }
  make -j"${jobs}" all-libiberty all-bfd all-opcodes all-libsframe MAKEINFO=true >make.log 2>&1 ||
    { tail -n 60 make.log >&2; fail "binutils library build failed"; }
  make -j"${jobs}" all-gas all-ld MAKEINFO=true >>make.log 2>&1 ||
    { tail -n 60 make.log >&2; fail "binutils build failed"; }
)
install -d -m 0755 "${prefix}" "${prefix}/bin"
install -m 0755 "${work}/build/binutils/gas/as-new" "${prefix}/bin/as"
install -m 0755 "${work}/build/binutils/ld/ld-new" "${prefix}/bin/ld"

# GMP, MPFR and MPC are built in-tree from the locked releases and linked
# statically, so the compiler does not depend on the image's own copies.
ln -s "${gmp_source}" "${gcc_source}/gmp"
ln -s "${mpfr_source}" "${gcc_source}/mpfr"
ln -s "${mpc_source}" "${gcc_source}/mpc"

# GCC decides what assembly it may emit by probing an assembler and a linker
# at configure time. The bundle probed its own binutils release; a newer
# system assembler accepts directives (such as .base64) that would change the
# compiler's output. Probe the twin tools built above.
mkdir -p "${work}/build/gcc"
(
  cd "${work}/build/gcc"
  "${gcc_source}/configure" --build="${build_triple}" --host="${build_triple}" --target="${target}" \
    --prefix="${configured_prefix}" --with-sysroot="${sysroot}" --enable-languages=c,c++ \
    --with-as="${prefix}/bin/as" --with-ld="${prefix}/bin/ld" \
    --disable-bootstrap --disable-shared --enable-threads=posix --disable-nls \
    --disable-multilib --disable-libssp --disable-libada --disable-libquadmath \
    --disable-libgomp --disable-libvtv --disable-libstdcxx --disable-libsanitizer \
    --disable-libatomic --disable-libcc1 --disable-libitm --disable-lto --disable-plugin \
    --disable-gcov --disable-c++-tools --disable-libgdiagnostics --without-zstd \
    --disable-werror --enable-checking=release --disable-fixincludes --without-headers \
    --with-arch=x86-64 --with-tune=generic \
    --with-stage1-ldflags='-static-libstdc++ -static-libgcc' \
    CFLAGS="${hostflags}" CXXFLAGS="${hostflags}" MAKEINFO=true >configure.log 2>&1 ||
    { tail -n 40 configure.log >&2; fail "GCC configure failed"; }
  make -j"${jobs}" all-gcc CFLAGS="${hostflags}" CXXFLAGS="${hostflags}" MAKEINFO=true >make.log 2>&1 ||
    { tail -n 80 make.log >&2; fail "GCC build failed"; }
  grep -qx "ORIGINAL_AS_FOR_TARGET = ${prefix}/bin/as" gcc/Makefile ||
    fail "GCC did not configure the twin assembler"
  grep -qx "ORIGINAL_LD_FOR_TARGET = ${prefix}/bin/ld" gcc/Makefile ||
    fail "GCC did not configure the twin linker"
  grep -qx 'static const char thread_model\[\] = "posix";' gcc/configargs.h ||
    fail "GCC was not configured for POSIX threads"
)
install -m 0755 "${work}/build/gcc/gcc/cc1" "${prefix}/bin/cc1"
install -m 0755 "${work}/build/gcc/gcc/cc1plus" "${prefix}/bin/cc1plus"
strip --strip-unneeded "${prefix}/bin/as" "${prefix}/bin/ld" "${prefix}/bin/cc1" "${prefix}/bin/cc1plus"

# The bundle's sysroot, at the path the bundle's plan names.
install -d -m 0755 "${sysroot}"
tar -xf "${bundle}/sysroot.tar" -C "${sysroot}" --no-same-owner --no-same-permissions
chown -R 0:0 "${sysroot}" "${prefix}"
chmod -R u=rwX,go=rX "${sysroot}" "${prefix}"

install -d -m 0755 "${prefix}/licenses"
if [[ -d "${bundle}/licenses" ]]; then
  cp -R "${bundle}/licenses/." "${prefix}/licenses/"
fi
install -m 0644 "${manifest}" "${prefix}/gcc-toolchain.v1.json"
install -m 0644 "${lock}" "${prefix}/sources.lock.json"

tool_entry() {
  jq -n --arg path "${prefix}/bin/$1" --arg sha256 "$(sha256sum "${prefix}/bin/$1" | cut -d' ' -f1)" '{path: $path, sha256: $sha256}'
}
jq -n \
  --arg manifestSha256 "${manifest_sha256}" \
  --arg bundleSha256 "${bundle_sha256}" \
  --arg bundleUrl "${bundle_url}" \
  --arg sourcesLockSha256 "$(sha256sum "${lock}" | cut -d' ' -f1)" \
  --arg binutilsVersion "$(jq -r '.sources.binutils.version' "${lock}")" \
  --arg hostCompiler "$(gcc --version | head -n 1)" \
  --slurpfile manifest "${manifest}" \
  --argjson cc1 "$(tool_entry cc1)" --argjson cc1plus "$(tool_entry cc1plus)" \
  --argjson as "$(tool_entry as)" --argjson ld "$(tool_entry ld)" '
  {
    schemaVersion: 1,
    kind: "aonohako-gcc-bundle-twin",
    manifestSha256: $manifestSha256,
    bundleSha256: $bundleSha256,
    bundleUrl: $bundleUrl,
    sourcesLockSha256: $sourcesLockSha256,
    target: $manifest[0].target,
    compilerVersion: $manifest[0].compiler.version,
    binutilsVersion: $binutilsVersion,
    cpuProfiles: $manifest[0].cpuProfiles,
    sysrootPath: $manifest[0].sysrootPath,
    sysrootSha256: $manifest[0].assets.sysroot.sha256,
    gccInstallation: $manifest[0].gccInstallation,
    resourceDir: $manifest[0].resourceDir,
    hostCompiler: $hostCompiler,
    tools: {cc1: $cc1, cc1plus: $cc1plus, as: $as, ld: $ld}
  }' > "${prefix}/toolchain.json"
chmod 0644 "${prefix}/toolchain.json"

# The tools must run and produce a working static executable before the image
# is accepted. Byte identity with the browser bundle is checked afterwards by
# `aonohako-selftest`, which compiles through the real request path.
gcc_dir=$(jq -r '.gccInstallation' "${manifest}")
resource_dir=$(jq -r '.resourceDir' "${manifest}")
lib_dir="${sysroot}/usr/lib/${target}"
check="${work}/check"
mkdir -p "${check}"
printf '%s\n' '#include <stdio.h>' 'int main(void) { puts("twin-ok"); return 0; }' > "${check}/main.c"
"${prefix}/bin/cc1" -quiet -m64 -march=x86-64 -mtune=generic -O2 -std=gnu17 -fno-pie \
  -fasynchronous-unwind-tables -fdiagnostics-color=never -isysroot "${sysroot}" \
  -isystem "${resource_dir}" -isystem "${gcc_dir}/include-fixed" \
  -isystem "${sysroot}/usr/include/${target}" -isystem "${sysroot}/usr/include" \
  "${check}/main.c" -o "${check}/program.s"
"${prefix}/bin/as" --64 -o "${check}/program.o" "${check}/program.s"
"${prefix}/bin/ld" -m elf_x86_64 --sysroot="${sysroot}" -static -o "${check}/program.elf" \
  "${lib_dir}/crt1.o" "${lib_dir}/crti.o" "${gcc_dir}/crtbeginT.o" \
  "-L${gcc_dir}" "-L${lib_dir}" "-L${sysroot}/lib/${target}" "${check}/program.o" \
  --start-group -lm -lgcc -lgcc_eh -lc --end-group "${gcc_dir}/crtend.o" "${lib_dir}/crtn.o"
[[ "$("${check}/program.elf")" == twin-ok ]] || fail "twin toolchain produced a broken executable"

if (( ${#added_packages[@]} )); then
  DEBIAN_FRONTEND=noninteractive apt-get purge -y "${added_packages[@]}"
fi
if (( ${#missing_packages[@]} )); then
  apt-get clean
  rm -rf /var/lib/apt/lists/*
fi
echo "installed GCC bundle twin ${manifest_sha256} (GCC ${compiler_version}) in ${prefix}"
