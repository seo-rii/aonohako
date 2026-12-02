//go:build linux

package timing

import (
	"fmt"

	"golang.org/x/sys/unix"
)

// DisableTransparentHugePages sets the process memory policy inherited across
// fork and exec. The readback must report completely disabled, not except-advised.
func DisableTransparentHugePages() error {
	if err := unix.Prctl(unix.PR_SET_THP_DISABLE, 1, 0, 0, 0); err != nil {
		return fmt.Errorf("set transparent hugepage policy: %w", err)
	}
	mode, err := unix.PrctlRetInt(unix.PR_GET_THP_DISABLE, 0, 0, 0, 0)
	if err != nil {
		return fmt.Errorf("read transparent hugepage policy: %w", err)
	}
	if mode != 1 {
		return fmt.Errorf("transparent hugepage disable mode is %d, expected 1", mode)
	}
	return nil
}
