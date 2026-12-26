//go:build !linux

package compile

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
)

// The sandbox helper is Linux-only. This fallback keeps the same permission
// model for development builds and refuses to follow symlinks it can observe.
func hardenCommandWorkspace(workDir string, scopedRel []string, uid, gid int) error {
	scoped := make(map[string]struct{}, len(scopedRel))
	for _, rel := range scopedRel {
		scoped[rel] = struct{}{}
	}
	err := filepath.WalkDir(workDir, func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			if errors.Is(walkErr, fs.ErrNotExist) {
				return nil
			}
			return walkErr
		}
		if !d.IsDir() {
			return nil
		}
		if path != workDir {
			rel, err := filepath.Rel(workDir, path)
			if err != nil {
				return err
			}
			if _, ok := scoped[rel]; ok {
				return filepath.SkipDir
			}
		}
		return os.Chmod(path, 0o777|os.ModeSticky)
	})
	if err != nil {
		return err
	}
	return prepareScopedWorkspaceDirs(workDir, scopedRel, uid, gid)
}

func prepareScopedWorkspaceDirs(workDir string, scopedRel []string, uid, gid int) error {
	for _, rel := range scopedRel {
		dir := filepath.Join(workDir, rel)
		if err := os.MkdirAll(dir, 0o700); err != nil {
			return err
		}
		info, err := os.Lstat(dir)
		if err != nil {
			return err
		}
		if !info.IsDir() {
			return fmt.Errorf("workspace directory %s is not a plain directory", rel)
		}
		if err := os.Lchown(dir, uid, gid); err != nil {
			return err
		}
		if err := os.Chmod(dir, 0o700); err != nil {
			return err
		}
	}
	return nil
}
