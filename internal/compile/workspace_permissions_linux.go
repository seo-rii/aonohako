//go:build linux

package compile

import (
	"errors"
	"fmt"
	"io/fs"
	"path/filepath"
	"strings"

	"golang.org/x/sys/unix"
)

// Earlier sandboxed commands in the same compile request may have run untrusted
// code that owns the scoped directories and can rename them inside the sticky
// workspace root. Every root-side permission change therefore goes through a
// descriptor resolved beneath the workspace without following any link.
var workspaceDirResolve = unix.RESOLVE_BENEATH | unix.RESOLVE_NO_SYMLINKS | unix.RESOLVE_NO_MAGICLINKS | unix.RESOLVE_NO_XDEV

func openWorkspaceDirAt(dirfd int, rel string) (int, error) {
	return unix.Openat2(dirfd, rel, &unix.OpenHow{
		Flags:   unix.O_RDONLY | unix.O_DIRECTORY | unix.O_CLOEXEC,
		Resolve: uint64(workspaceDirResolve),
	})
}

func openWorkspaceRoot(workDir string) (int, error) {
	return unix.Open(workDir, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
}

// hardenCommandWorkspace makes shared directories sticky and writable and gives
// each scoped directory to the sandbox identity with private permissions.
func hardenCommandWorkspace(workDir string, scopedRel []string, uid, gid int) error {
	rootFD, err := openWorkspaceRoot(workDir)
	if err != nil {
		return err
	}
	defer unix.Close(rootFD)

	scoped := make(map[string]struct{}, len(scopedRel))
	for _, rel := range scopedRel {
		scoped[rel] = struct{}{}
	}
	if err := unix.Fchmod(rootFD, 0o1777); err != nil {
		return err
	}
	err = filepath.WalkDir(workDir, func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			if errors.Is(walkErr, fs.ErrNotExist) {
				return nil
			}
			return walkErr
		}
		if path == workDir || !d.IsDir() {
			return nil
		}
		rel, err := filepath.Rel(workDir, path)
		if err != nil {
			return err
		}
		if _, ok := scoped[rel]; ok {
			return filepath.SkipDir
		}
		fd, err := openWorkspaceDirAt(rootFD, rel)
		if err != nil {
			// The entry was removed or replaced after it was listed. It is no
			// longer a directory beneath the workspace, so neither change it
			// nor descend into it.
			if errors.Is(err, unix.ENOENT) || errors.Is(err, unix.ELOOP) || errors.Is(err, unix.ENOTDIR) || errors.Is(err, unix.EXDEV) {
				return filepath.SkipDir
			}
			return err
		}
		defer unix.Close(fd)
		return unix.Fchmod(fd, 0o1777)
	})
	if err != nil {
		return err
	}
	for _, rel := range scopedRel {
		if err := prepareScopedDirAt(rootFD, rel, uid, gid); err != nil {
			return err
		}
	}
	return nil
}

// prepareScopedWorkspaceDirs creates each directory if needed and gives it to
// the sandbox identity with mode 0700. A symlink anywhere on the path fails.
func prepareScopedWorkspaceDirs(workDir string, scopedRel []string, uid, gid int) error {
	rootFD, err := openWorkspaceRoot(workDir)
	if err != nil {
		return err
	}
	defer unix.Close(rootFD)
	for _, rel := range scopedRel {
		if err := prepareScopedDirAt(rootFD, rel, uid, gid); err != nil {
			return err
		}
	}
	return nil
}

func prepareScopedDirAt(rootFD int, rel string, uid, gid int) error {
	clean := filepath.Clean(rel)
	if clean == "." || filepath.IsAbs(clean) || clean == ".." || strings.HasPrefix(clean, "../") {
		return fmt.Errorf("invalid workspace directory: %q", rel)
	}
	fd := rootFD
	closeCurrent := func() {
		if fd != rootFD {
			_ = unix.Close(fd)
		}
	}
	for _, part := range strings.Split(clean, string(filepath.Separator)) {
		if err := unix.Mkdirat(fd, part, 0o700); err != nil && !errors.Is(err, unix.EEXIST) {
			closeCurrent()
			return fmt.Errorf("create workspace directory %s: %w", clean, err)
		}
		next, err := openWorkspaceDirAt(fd, part)
		closeCurrent()
		if err != nil {
			return fmt.Errorf("workspace directory %s is not a plain directory: %w", clean, err)
		}
		fd = next
	}
	defer closeCurrent()
	if err := unix.Fchown(fd, uid, gid); err != nil {
		return err
	}
	return unix.Fchmod(fd, 0o700)
}
