package durante

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

// Test framing and size limits independently of lifecycle reconciliation.
// Each line decodes as one event. Repeating the same sequence number does
// not constitute a valid process tree.
func TestReadStreamLimits(t *testing.T) {
	dir := t.TempDir()
	file := filepath.Join(dir, "process-10.jsonl")
	for _, tc := range []struct {
		name         string
		width, count int
		ok           bool
	}{
		{"last permitted line width", maxLineBytes - 1, 1, true},
		{"first invalid line width", maxLineBytes, 1, false},
		{"both maxima", maxFileBytes/maxEvents - 1, maxEvents, true},
		{"one event too many", 180, maxEvents + 1, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if err := os.WriteFile(file, bytes.Repeat(framedEvent(tc.width), tc.count), 0600); err != nil {
				t.Fatal(err)
			}
			got, err := readStreams(dir)
			if tc.ok {
				if err != nil || len(got[10]) != tc.count || got[10][tc.count-1].Event != "exec_failed" {
					t.Fatalf("got %d events, %v", len(got[10]), err)
				}
			} else if err == nil || got != nil {
				t.Fatal("invalid stream returned data")
			}
		})
	}
}

func framedEvent(width int) []byte {
	const eventLine = `{"schema":1,"client_version":1,"authority":"diagnostic_only","metric":"x","pid":10,"segment":"10-1","seq":2,"event":"exec_failed","syscall":59,"result":-1}`
	return []byte(eventLine + string(bytes.Repeat([]byte{' '}, width-len(eventLine))) + "\n")
}

func BenchmarkReadOversizedEventCount(b *testing.B) {
	dir := b.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "process-10.jsonl"), bytes.Repeat([]byte{'\n'}, maxFileBytes), 0600); err != nil {
		b.Fatal(err)
	}
	b.ReportAllocs()
	for b.Loop() {
		if _, err := readStreams(dir); err == nil || err.Error() != "event count exceeded" {
			b.Fatalf("unexpected read result: %v", err)
		}
	}
}
