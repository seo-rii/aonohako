package durante

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func cachedInstallation(cfg Config) bool {
	installationCache.Lock()
	defer installationCache.Unlock()
	return installationCache.valid && installationCache.drrun == cfg.Drrun && installationCache.client == cfg.Client
}

// Rewrite a file with the same size and restore its modification time, so
// only its change time can reveal the write.
func rewriteSameSize(t *testing.T, path string) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	data[0] ^= 1
	if err := os.WriteFile(path, data, info.Mode().Perm()); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(path, info.ModTime(), info.ModTime()); err != nil {
		t.Fatal(err)
	}
}

// Paths changed within the last second are verified on every snapshot: the
// kernel's coarse change times could not tell a second change apart.
func TestRecentlyChangedInstallationIsNeverCached(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("installation snapshots are cached only with Linux inode metadata")
	}
	root := t.TempDir()
	cfg := Config{Drrun: runtimeInstallationFixture(t, root), Client: runtimeClientFixture(t, root)}
	first, err := snapshotInstallation(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if cachedInstallation(cfg) {
		t.Fatal("cached an installation changed within the settling interval")
	}
	rewriteSameSize(t, cfg.Drrun)
	changed, err := snapshotInstallation(cfg)
	if err != nil || changed.LauncherSHA256 == first.LauncherSHA256 {
		t.Fatalf("same-tick launcher rewrite was not rehashed: %+v, %v", changed, err)
	}
}

// A settled installation is reused while every checked path keeps its
// metadata. A same-size rewrite with its modification time restored, a
// permission change and a replacement all verify afresh.
func TestSettledInstallationSnapshotReverifiesAnyChangedPath(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("installation snapshots are cached only with Linux inode metadata")
	}
	installationNow = func() time.Time { return time.Now().Add(2 * installationSettled) }
	t.Cleanup(func() { installationNow = time.Now })
	root := t.TempDir()
	cfg := Config{Drrun: runtimeInstallationFixture(t, root), Client: runtimeClientFixture(t, root)}
	first, err := snapshotInstallation(cfg)
	if err != nil || !cachedInstallation(cfg) {
		t.Fatalf("settled installation was not cached: %+v, %v", first, err)
	}
	if again, err := snapshotInstallation(cfg); err != nil || again != first {
		t.Fatalf("unchanged installation: %+v, %v", again, err)
	}
	// A later write lands in a later clock tick than the fixture's creation.
	time.Sleep(50 * time.Millisecond)
	rewriteSameSize(t, cfg.Drrun)
	changed, err := snapshotInstallation(cfg)
	if err != nil || changed.LauncherSHA256 == first.LauncherSHA256 || changed.ClientSHA256 != first.ClientSHA256 {
		t.Fatalf("same-size launcher rewrite was not rehashed: %+v, %v", changed, err)
	}
	release := filepath.Join(root, "lib64/release")
	if err := os.Chmod(release, 0775); err != nil {
		t.Fatal(err)
	}
	if _, err := snapshotInstallation(cfg); err == nil {
		t.Fatal("writable runtime directory accepted from a cached snapshot")
	}
	if err := os.Chmod(release, 0755); err != nil {
		t.Fatal(err)
	}
	if _, err := snapshotInstallation(cfg); err != nil {
		t.Fatal(err)
	}
	replacement := filepath.Join(root, "replacement.so")
	if err := os.WriteFile(replacement, clientELF(t, SourceCommit, SourceCommit), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(replacement, cfg.Client); err != nil {
		t.Fatal(err)
	}
	if _, err := snapshotInstallation(cfg); err == nil {
		t.Fatal("replaced client accepted from a cached snapshot")
	}
}
