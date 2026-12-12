package runtimepacks

import (
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"

	"aonohako/internal/gccbundletest"
)

// The twin installer reaches the image build only through its bind mount, and
// the bundle it pins must be the one the golden executables were recorded for.
func TestGCCBundleTwinInstallerIsWiredAndPinned(t *testing.T) {
	root := filepath.Join("..", "..")
	dockerfile, err := os.ReadFile(filepath.Join(root, "docker", "runtime.Dockerfile"))
	if err != nil {
		t.Fatal(err)
	}
	const mount = "--mount=type=bind,source=scripts/install_gcc_bundle_twin.sh,target=/tmp/aonohako-install-gcc-bundle-twin.sh,ro"
	if strings.Count(string(dockerfile), mount) != 1 {
		t.Fatalf("runtime.Dockerfile must bind-mount the twin installer exactly once")
	}
	if strings.Index(string(dockerfile), mount) > strings.Index(string(dockerfile), "env -u INSTALL_SCRIPT") {
		t.Fatal("the twin installer mount must belong to the RUN that executes INSTALL_SCRIPT")
	}

	catalog, err := LoadCatalog(filepath.Join(root, "runtime-images.yml"))
	if err != nil {
		t.Fatal(err)
	}
	const invoke = "bash /tmp/aonohako-install-gcc-bundle-twin.sh"
	script := catalog.Profiles["type-i"].Install.Script
	compiler := slices.IndexFunc(script, func(line string) bool { return strings.Contains(line, "-t sid gcc-16 g++-16") })
	if compiler < 0 || slices.Index(script, invoke) < compiler {
		t.Fatalf("type-i must install the twin after its host compiler: %q", script)
	}
	for name, profile := range catalog.Profiles {
		if name != "type-i" && slices.Contains(profile.Install.Script, invoke) {
			t.Fatalf("profile %s builds the twin; only type-i is expected to pay for it", name)
		}
	}

	installer, err := os.ReadFile(filepath.Join(root, "scripts", "install_gcc_bundle_twin.sh"))
	if err != nil {
		t.Fatal(err)
	}
	golden, err := gccbundletest.Load()
	if err != nil {
		t.Fatal(err)
	}
	pinned := regexp.MustCompile(`(?m)^manifest_sha256=\$\{AONOHAKO_GCC_BUNDLE_MANIFEST_SHA256:-([0-9a-f]{64})\}$`).FindSubmatch(installer)
	if pinned == nil || string(pinned[1]) != golden.ManifestSHA256 {
		t.Fatalf("installer manifest pin %q does not match the golden record %s", pinned, golden.ManifestSHA256)
	}
	for _, marker := range []string{
		"set -euo pipefail",
		`bundle_sha256=${AONOHAKO_GCC_BUNDLE_SHA256:-`,
		"sha256sum -c -",
		"unsigned int hash;",
		`--with-as="${prefix}/bin/as"`,
	} {
		if !strings.Contains(string(installer), marker) {
			t.Fatalf("installer is missing %q", marker)
		}
	}
}
