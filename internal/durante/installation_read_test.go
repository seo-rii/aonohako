package durante

import (
	"errors"
	"io"
	"strings"
	"testing"
	"testing/iotest"
)

func TestReadInstallationData(t *testing.T) {
	for _, tc := range []struct {
		name string
		r    io.Reader
		ok   bool
	}{
		{"exact", strings.NewReader("abc"), true},
		{"partial reads", iotest.OneByteReader(strings.NewReader("abc")), true},
		{"data with EOF", iotest.DataErrReader(strings.NewReader("abc")), true},
		{"short", strings.NewReader("ab"), false},
		{"long", strings.NewReader("abcd"), false},
		{"error before data", iotest.ErrReader(errors.New("read failed")), false},
		{"error with last byte", iotest.DataErrReader(io.MultiReader(strings.NewReader("abc"), iotest.ErrReader(errors.New("read failed")))), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data, err := readInstallationData(tc.r, 3)
			if tc.ok {
				if err != nil || string(data) != "abc" {
					t.Fatalf("read returned %q, %v", data, err)
				}
			} else if err == nil || data != nil {
				t.Fatalf("invalid read returned %q, %v", data, err)
			}
		})
	}
}
