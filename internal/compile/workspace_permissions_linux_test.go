//go:build linux

package compile

import (
	"context"
	"os"
	"path/filepath"
	"syscall"
	"testing"
	"time"

	"aonohako/internal/model"

	"golang.org/x/sys/unix"
)

func newVictimDir(t *testing.T) (string, os.FileInfo) {
	t.Helper()
	victim := filepath.Join(t.TempDir(), "victim")
	if err := os.Mkdir(victim, 0o755); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(victim)
	if err != nil {
		t.Fatal(err)
	}
	return victim, info
}

func assertVictimUnchanged(t *testing.T, victim string, before os.FileInfo) {
	t.Helper()
	after, err := os.Stat(victim)
	if err != nil {
		t.Fatal(err)
	}
	if after.Mode() != before.Mode() {
		t.Fatalf("victim mode changed from %v to %v", before.Mode(), after.Mode())
	}
	beforeStat := before.Sys().(*syscall.Stat_t)
	afterStat := after.Sys().(*syscall.Stat_t)
	if afterStat.Uid != beforeStat.Uid || afterStat.Gid != beforeStat.Gid {
		t.Fatalf("victim owner changed from %d:%d to %d:%d", beforeStat.Uid, beforeStat.Gid, afterStat.Uid, afterStat.Gid)
	}
}

func TestHardenCommandWorkspaceRejectsSymlinkedScopedDir(t *testing.T) {
	workDir := t.TempDir()
	victim, before := newVictimDir(t)
	if err := os.Symlink(victim, filepath.Join(workDir, ".tmp")); err != nil {
		t.Fatal(err)
	}

	err := hardenCommandWorkspace(workDir, []string{".tmp"}, os.Getuid(), os.Getgid())
	if err == nil {
		t.Fatal("hardenCommandWorkspace() followed a symlinked scoped directory")
	}
	assertVictimUnchanged(t, victim, before)
}

func TestHardenCommandWorkspaceSkipsSymlinkedSharedDir(t *testing.T) {
	workDir := t.TempDir()
	victim, before := newVictimDir(t)
	if err := os.Mkdir(filepath.Join(workDir, "src"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(victim, filepath.Join(workDir, "src", "link")); err != nil {
		t.Fatal(err)
	}

	if err := hardenCommandWorkspace(workDir, nil, os.Getuid(), os.Getgid()); err != nil {
		t.Fatalf("hardenCommandWorkspace(): %v", err)
	}
	assertVictimUnchanged(t, victim, before)
	info, err := os.Stat(filepath.Join(workDir, "src"))
	if err != nil {
		t.Fatal(err)
	}
	if got := info.Mode() & (os.ModePerm | os.ModeSticky); got != 0o777|os.ModeSticky {
		t.Fatalf("shared directory mode = %v, want sticky 0777", got)
	}
}

func TestPrepareScopedWorkspaceDirsRejectsSymlinkedParent(t *testing.T) {
	workDir := t.TempDir()
	victim, before := newVictimDir(t)
	if err := os.Symlink(victim, filepath.Join(workDir, ".cargo-home")); err != nil {
		t.Fatal(err)
	}

	err := prepareScopedWorkspaceDirs(workDir, []string{filepath.Join(".cargo-home", "registry")}, os.Getuid(), os.Getgid())
	if err == nil {
		t.Fatal("prepareScopedWorkspaceDirs() followed a symlinked parent")
	}
	assertVictimUnchanged(t, victim, before)
	if _, err := os.Lstat(filepath.Join(victim, "registry")); !os.IsNotExist(err) {
		t.Fatalf("directory created through symlink: %v", err)
	}
}

func TestHardenCommandWorkspaceAssignsScopedDirs(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root to assign the sandbox identity")
	}
	workDir := t.TempDir()
	if err := os.Mkdir(filepath.Join(workDir, ".cache"), 0o755); err != nil {
		t.Fatal(err)
	}

	if err := hardenCommandWorkspace(workDir, []string{".tmp", ".cache"}, 65532, 65532); err != nil {
		t.Fatalf("hardenCommandWorkspace(): %v", err)
	}
	for _, rel := range []string{".tmp", ".cache"} {
		info, err := os.Lstat(filepath.Join(workDir, rel))
		if err != nil {
			t.Fatal(err)
		}
		stat := info.Sys().(*syscall.Stat_t)
		if !info.IsDir() || info.Mode().Perm() != 0o700 || stat.Uid != 65532 || stat.Gid != 65532 {
			t.Fatalf("%s = %v %d:%d, want private sandbox-owned directory", rel, info.Mode(), stat.Uid, stat.Gid)
		}
	}
}

func TestOpenArtifactRejectsFIFOWithoutBlocking(t *testing.T) {
	root := t.TempDir()
	if err := unix.Mkfifo(filepath.Join(root, "Main"), 0o644); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		artifact, err := openArtifact(root, "Main")
		if err == nil {
			artifact.cleanup()
		}
		done <- err
	}()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("openArtifact() accepted a FIFO")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("openArtifact() blocked on a FIFO without a writer")
	}
}

// Every sandboxed command re-prepares the workspace. A command earlier in the
// same request may have replaced a scoped directory, so that preparation must
// not change the link target even when the later command never starts.
func TestRunSandboxedCommandDoesNotFollowSymlinkedScopedDir(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires the root-backed compile parent")
	}
	workDir := t.TempDir()
	victim, before := newVictimDir(t)
	if err := os.Symlink(victim, filepath.Join(workDir, ".tmp")); err != nil {
		t.Fatal(err)
	}

	_, _, status, _ := runSandboxedCommand(context.Background(), workDir, "aonohako-test-missing-compiler", nil, nil)
	if status != model.CompileStatusInternal {
		t.Fatalf("status = %q, want %q", status, model.CompileStatusInternal)
	}
	assertVictimUnchanged(t, victim, before)
}
