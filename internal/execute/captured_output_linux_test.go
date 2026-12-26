//go:build linux

package execute

import (
	"os"
	"path/filepath"
	"testing"
	"time"

	"golang.org/x/sys/unix"
)

func TestOpenWorkspaceReadOnlyRejectsFIFOWithoutBlocking(t *testing.T) {
	root := t.TempDir()
	ws := Workspace{RootDir: root, BoxDir: filepath.Join(root, "box")}
	for _, dir := range []string{ws.BoxDir, filepath.Join(root, "__img__")} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
	}
	for _, rel := range []string{"out.txt", "__img__/images.jsonl"} {
		base := ws.BoxDir
		if rel == "__img__/images.jsonl" {
			base = root
		}
		if err := unix.Mkfifo(filepath.Join(base, rel), 0o644); err != nil {
			t.Fatal(err)
		}
		done := make(chan error, 1)
		go func() {
			output, err := openWorkspaceReadOnly(ws, rel)
			if err == nil {
				output.cleanup()
			}
			done <- err
		}()
		select {
		case err := <-done:
			if err == nil {
				t.Fatalf("openWorkspaceReadOnly(%q) accepted a FIFO", rel)
			}
		case <-time.After(2 * time.Second):
			t.Fatalf("openWorkspaceReadOnly(%q) blocked on a FIFO without a writer", rel)
		}
	}
}

func TestOpenWorkspaceReadOnlyReadsRegularFileInBlockingMode(t *testing.T) {
	root := t.TempDir()
	ws := Workspace{RootDir: root, BoxDir: filepath.Join(root, "box")}
	if err := os.MkdirAll(ws.BoxDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(ws.BoxDir, "out.txt"), []byte("42\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	output, err := openWorkspaceReadOnly(ws, "out.txt")
	if err != nil {
		t.Fatalf("openWorkspaceReadOnly(): %v", err)
	}
	defer output.cleanup()
	flags, err := unix.FcntlInt(output.file.Fd(), unix.F_GETFL, 0)
	if err != nil {
		t.Fatal(err)
	}
	if flags&unix.O_NONBLOCK != 0 {
		t.Fatal("captured output descriptor kept O_NONBLOCK")
	}
	buf := make([]byte, 8)
	n, err := output.file.Read(buf)
	if err != nil || string(buf[:n]) != "42\n" {
		t.Fatalf("Read() = %q, %v", buf[:n], err)
	}
}
