//go:build linux

package timing

import (
	"os"
	"os/exec"
	"testing"

	"golang.org/x/sys/unix"
)

// Change the test child's address space policy, leaving the test runner alone.
func TestDisableTransparentHugePages(t *testing.T) {
	const child = "AONOHAKO_TEST_STANDARD_THP_CHILD"
	if os.Getenv(child) == "" {
		cmd := exec.Command(os.Args[0], "-test.run=^TestDisableTransparentHugePages$")
		cmd.Env = append(os.Environ(), child+"=1")
		if output, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("THP subprocess: %v: %s", err, output)
		}
		return
	}
	if err := DisableTransparentHugePages(); err != nil {
		t.Fatal(err)
	}
	mode, err := unix.PrctlRetInt(unix.PR_GET_THP_DISABLE, 0, 0, 0, 0)
	if err != nil || mode != 1 {
		t.Fatalf("read back THP mode: %d, %v", mode, err)
	}
}
