//go:build linux

package execute

import (
	"fmt"
	"os"

	"golang.org/x/sys/unix"
)

// newCommunicationSeedFile returns an anonymous, unlinked file that holds the
// match seed. The manager inherits it as a descriptor instead of receiving the
// seed in argv, which any local process can read through /proc/<pid>/cmdline.
// The seed is written with pwrite so the inherited offset stays at zero: the
// manager can read the descriptor directly or reopen /proc/self/fd/<n>.
func newCommunicationSeedFile(seed string, uid, gid int) (*os.File, error) {
	fd, err := unix.MemfdCreate("aonohako-match-seed", unix.MFD_CLOEXEC)
	if err != nil {
		return nil, fmt.Errorf("create match seed file: %w", err)
	}
	file := os.NewFile(uintptr(fd), "aonohako-match-seed")
	if written, err := unix.Pwrite(fd, []byte(seed), 0); err != nil || written != len(seed) {
		_ = file.Close()
		if err == nil {
			err = fmt.Errorf("short write")
		}
		return nil, fmt.Errorf("write match seed file: %w", err)
	}
	if err := unix.Fchown(fd, uid, gid); err != nil {
		_ = file.Close()
		return nil, fmt.Errorf("chown match seed file: %w", err)
	}
	if err := unix.Fchmod(fd, 0o400); err != nil {
		_ = file.Close()
		return nil, fmt.Errorf("chmod match seed file: %w", err)
	}
	return file, nil
}
