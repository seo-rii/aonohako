package durante

import (
	"os"
	"path/filepath"
	"testing"
)

func BenchmarkInstallationV13(b *testing.B) {
	root := os.Getenv("AONOHAKO_BENCH_V13_ROOT")
	if root == "" {
		b.Skip("set AONOHAKO_BENCH_V13_ROOT to the sealed v13 fixture")
	}
	cfg := Config{
		Drrun:  filepath.Join(root, "dynamorio/bin64/drrun"),
		Client: filepath.Join(root, "lib/libdurante.so"),
	}
	for _, file := range []struct {
		name    string
		path    string
		maximum int64
	}{
		{"manifest", filepath.Join(root, "dynamorio/.durante-runtime.json"), 65536},
		{"launcher", cfg.Drrun, 64 << 20},
		{"client", cfg.Client, 64 << 20},
	} {
		b.Run(file.name, func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				if _, err := installationFile(file.path, file.maximum); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
	want, err := snapshotInstallation(cfg)
	if err != nil || want.LauncherSHA256 != "0d059cb874edc7cfea3036c65dc975c1b0504464182980036a062df7d9bc206b" ||
		want.ClientSHA256 != "a7098cd6b5fa0da85ca1ef5659a1a0af61191e3aefcad8b09b18ab6ad8933c99" ||
		want.CoreSHA256 != "621b4ac63d0b2641574e42dba1cbd0bf71f4ec102d22fe1a2cc5305405ff6b0f" {
		b.Fatalf("wrong sealed installation: %+v, %v", want, err)
	}
	for _, cell := range []struct {
		name      string
		snapshots int
	}{{"snapshot", 1}, {"two_snapshots", 2}} {
		b.Run(cell.name, func(b *testing.B) {
			b.ReportAllocs()
			for b.Loop() {
				for range cell.snapshots {
					got, err := snapshotInstallation(cfg)
					if err != nil || got != want {
						b.Fatalf("installation changed during snapshot: %+v, %v", got, err)
					}
				}
			}
		})
	}
}
