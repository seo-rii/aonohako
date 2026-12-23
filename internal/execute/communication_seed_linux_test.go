//go:build linux

package execute

import (
	"io"
	"os"
	"strconv"
	"strings"
	"testing"
)

func TestCommunicationSeedFileIsReadableFromDescriptorAndProcPath(t *testing.T) {
	for _, seed := range []string{strings.Repeat("3", 64), ""} {
		file, err := newCommunicationSeedFile(seed, os.Getuid(), os.Getgid())
		if err != nil {
			t.Fatalf("newCommunicationSeedFile(%q): %v", seed, err)
		}
		info, err := file.Stat()
		if err != nil {
			t.Fatal(err)
		}
		if !info.Mode().IsRegular() || info.Mode().Perm() != 0o400 || info.Size() != int64(len(seed)) {
			t.Fatalf("seed file mode=%v size=%d, want regular 0400 of %d bytes", info.Mode(), info.Size(), len(seed))
		}
		// The inherited descriptor must start at offset zero.
		direct, err := io.ReadAll(file)
		if err != nil || string(direct) != seed {
			t.Fatalf("direct read = %q, %v; want %q", direct, err, seed)
		}
		// Reopening the descriptor path, as managers do for every other
		// /proc/self/fd argument, must not block and must see the same bytes.
		reopened, err := os.ReadFile("/proc/self/fd/" + strconv.Itoa(int(file.Fd())))
		if err != nil || string(reopened) != seed {
			t.Fatalf("reopened read = %q, %v; want %q", reopened, err, seed)
		}
		_ = file.Close()
	}
}
