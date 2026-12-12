# GCC bundle compile

A judge frontend can compile C and C++ submissions in the contestant's browser
with [`@wasm-idle/gcc`](https://github.com/seo-rii/wasm-idle/tree/main/packages/gcc),
which runs GCC's `cc1`/`cc1plus` and binutils' `as`/`ld` as WebAssembly modules
from a wasm-llvm `gcc-x86_64-linux-gnu` bundle and writes a static
x86-64 Linux executable. `POST /compile` accepts
`gcc_bundle_manifest_sha256` so that a worker compiles the same sources to the
same executable, byte for byte. A rejudge, or a submission from a client that
did not compile, then runs exactly the program the browser would have built.

Omitting the field keeps the existing compiler driver path unchanged.

```json
{
  "lang": "CPP17",
  "sources": [
    {"name": "Main.cpp", "data_b64": "aW50IG1haW4oKSB7IHJldHVybiAwOyB9Cg=="}
  ],
  "gcc_bundle_manifest_sha256": "b241298ff39c2d8b9fa572062b5f4c21863f6ff7bbd2b6b61809c2e2748cc5f3"
}
```

The value is the lowercase SHA-256 of the bundle's `gcc-toolchain.v1.json`,
which `@wasm-idle/gcc` reports as `identity.manifestSha256`.

## Why the ordinary path differs

The default C/C++ path runs the image's `gcc`/`g++` driver. Compared with the
browser bundle it differs in every stage, and each difference changes bytes:

| Stage | Browser bundle | Image compiler driver |
| --- | --- | --- |
| Compiler source | The GCC release the bundle locks | The distribution's package, a later snapshot of the release branch |
| Code model | `-fno-pie` | Position-independent by default |
| Headers and libraries | The bundle's sysroot | The image's glibc and libstdc++ |
| Assembler and linker | The binutils release the bundle locks | The distribution's binutils |
| Link line | Fixed by the bundle's plan | Chosen by the driver's specs |

Matching flags alone is therefore not enough. The worker needs the same
compiler, the same binutils and the same sysroot.

## The twin toolchain

`scripts/install_gcc_bundle_twin.sh` builds that toolchain from the bundle
itself. It downloads the bundle, checks the archive and manifest SHA-256 it was
given, and reads the bundle's `sources.lock.json`. It then builds GCC and
binutils from exactly the locked source archives and patches, with the
configuration of wasm-llvm's `producer/gcc-browser/build.sh` and this machine
as host instead of `wasm32-emscripten`. GMP, MPFR and MPC come from the locked
releases as well and are linked statically. The result is installed as:

| Path | Contents |
| --- | --- |
| `/opt/aonohako/gcc-bundle/bin` | Native `cc1`, `cc1plus`, `as` and `ld` |
| `/opt/aonohako/gcc-bundle/toolchain.json` | Bundle identity, versions and tool hashes |
| `/sysroot` | The bundle's `sysroot.tar`, at the path the bundle's plan names |

GCC is deterministic across hosts, so the native compiler writes the same
assembly as the WebAssembly one. Three details are needed for that to hold:

- **Probe tools.** GCC decides at configure time which assembler directives it
  may emit by running an assembler. The twin probes its own freshly built
  binutils, as the bundle did. A newer system assembler accepts directives such
  as `.base64` and would change the compiler's output.
- **No sysroot at configure time.** GCC reads target headers from the sysroot
  when one exists. The bundle's compiler was configured without one, so the
  installer refuses to run when `/sysroot` already exists and unpacks it last.
- **BFD hash width.** BFD accumulates symbol-name hashes in `unsigned long`,
  which is 32 bits in the bundle's wasm32 tools and 64 bits natively. The value
  decides hash-table traversal order, and with it the order of global symbols
  in `.symtab`. An unmodified native `ld` therefore writes a different symbol
  table for most C++ programs while every loaded section is identical. The
  installer changes that one declaration in `bfd_hash_hash` to `unsigned int`
  and fails if the locked binutils no longer contains exactly that line.

The installer builds on Linux x86-64 only. With three jobs it takes about
13 minutes and adds about 140 MB to the image. It installs the build tools it
is missing through `apt-get` and removes exactly those again.

In `runtime-images.yml` only the `type-i` profile runs the installer. The
script reaches the image build through a bind mount in
`docker/runtime.Dockerfile`. To follow a different bundle, set these before
the script runs, for example in a derived catalog:

| Variable | Meaning |
| --- | --- |
| `AONOHAKO_GCC_BUNDLE_URL` | Bundle archive (`gcc.tar.xz`) |
| `AONOHAKO_GCC_BUNDLE_SHA256` | SHA-256 of that archive |
| `AONOHAKO_GCC_BUNDLE_MANIFEST_SHA256` | SHA-256 of its `gcc-toolchain.v1.json` |
| `AONOHAKO_GCC_BUNDLE_ARCHIVE_DIR` | Optional directory of already downloaded archives; hashes are still checked |
| `AONOHAKO_GCC_BUNDLE_JOBS` | Parallel build jobs; defaults to `nproc` |

## What the worker runs

There is no compiler driver in the browser, and none here. The worker runs the
stages of wasm-idle's `gccCompilePlan` (`packages/gcc/src/plan.ts`) with the
same argv: one `cc1` or `cc1plus` and one `as` per translation unit, then one
`ld`. Every stage runs in the compile sandbox like any other compiler.

The job directory stands in for the browser's `/workspace`:

| Browser request | `/compile` request |
| --- | --- |
| `code`, compiled as `/workspace/main.c` or `main.cpp` | The primary unit: `entry_point` when it names a translation unit, otherwise the first one in `sources` |
| `files` | Every other entry of `sources`, at its submitted path |
| `sources` | The other translation units (`.c`, or `.cpp`/`.cc`/`.cxx`), in request order |
| `language`, `standard` | `lang` and `version`, as for any C/C++ compile |
| `optimization: "2"` | Fixed |
| `defines: ["ONLINE_JUDGE=1"]` | Fixed |
| `cpu: "x86-64"` | Fixed |

A browser that wants the same bytes sends those fixed values and the standard
the judge language selects, for example `c++17` for `CPP17`.

The compiler receives `-ffile-prefix-map=<job directory>=/workspace`, so
`__FILE__`, `assert` and `std::source_location` name `/workspace/...` as they
do in the browser. Diagnostics are rewritten to the browser's paths as well.

A request is rejected as `Invalid Request` when the browser could not have
built it: a source whose first path segment is a name the plan reserves
(`main.c`, `main.cpp`, `main.i`, `main.ii`, `program.s`, `program.o`,
`program.elf`, `program.N.s`, `program.N.o`), or more than 63 additional
translation units. `disallowed_cpu_features` cannot be combined with the
field, because that policy adds code generation flags the browser plan lacks.

## Availability

A worker with a twin installed lists `gcc-bundle-v1` in `GET /capabilities`
and describes it:

```json
{
  "capabilities": ["gcc-bundle-v1"],
  "gcc_bundle": {
    "manifest_sha256": "b241298ff39c2d8b9fa572062b5f4c21863f6ff7bbd2b6b61809c2e2748cc5f3",
    "compiler_version": "16.2.0",
    "binutils_version": "2.42",
    "sysroot_sha256": "c17b1b2743a0fc1f8703a4d55464a2c92fce0e2c8b0ee311273c1e99cbefcf51"
  }
}
```

A control plane compares `manifest_sha256` with the bundle its browsers load
before it sends the field. Only an embedded helper, which compiles locally,
advertises the capability.

| Condition | Result |
| --- | --- |
| Value is not 64 lowercase hexadecimal digits, the language is not C/C++, or `disallowed_cpu_features` is present | HTTP 400 `invalid_gcc_bundle_manifest_sha256` |
| No twin installed, or a twin of another bundle | `Invalid Request`, `reason_code: "gcc_bundle_unavailable"` |

The worker never falls back to the compiler driver for such a request. A
caller that prefers a different executable over none retries without the
field.

## Verification

- `internal/compile/testdata/gcc_bundle_plan_vectors.json` holds argv produced
  by `gccCompilePlan` itself. The Go planner must reproduce it exactly.
- `internal/gccbundletest` holds programs together with the SHA-256 of the
  executable the bundle's WebAssembly tools produce for them.
  `generate.mjs` in that directory regenerates or checks the record from a
  bundle and a wasm-idle checkout.
- With a twin installed, `go test ./internal/compile` and the
  `compile-execute` suite of `aonohako-selftest` compile those programs and
  require the recorded bytes. The selftest goes through `/compile` and the
  sandbox, and runs in the image smoke test.
- A test ties the installer's default bundle to the golden record, so the pin
  cannot move without new reference hashes.

## Limits

- Identity is over source bytes. The browser compiles the UTF-8 encoding of
  its `code` string, so `sources` must carry exactly those bytes. A file that
  is not valid UTF-8 has no browser equivalent.
- `__DATE__`, `__TIME__` and `__TIMESTAMP__` expand to the time of each
  compile. A program that uses them differs between any two builds.
- The job directory is not literally `/workspace`. A source that includes or
  embeds a file through an absolute `/workspace/...` path compiles in the
  browser and fails here.
- `-Wall` is not passed, because the browser plan does not pass it. Compiler
  diagnostics can also differ in how source lines are trimmed to the
  terminal width.
- The browser package accepts C99 to C23 and C++11 to C++26. The worker
  compiles any standard the judge language selects, but there is no browser
  executable to match for the others.
- The record describes one bundle. A twin of another bundle is installed and
  usable, but its byte identity is not checked by the tests above until
  `golden.json` is regenerated for it.
