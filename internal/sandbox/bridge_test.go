package sandbox

import (
	"bytes"
	"encoding/binary"
	"io"
	"math"
	"testing"

	"aonohako/internal/model"
)

func TestTargetReadyBaselineCompatibility(t *testing.T) {
	for _, tc := range []struct {
		name          string
		user, system  int64
		emit, request bool
	}{
		{"ordinary", 1000, 2000, false, false},
		{"older helper on a standard worker", 1000, 2000, false, true},
		{"measured zero", 0, 0, true, true},
		{"zero system", 5000, 0, true, true},
		{"nonzero components", 21000, 5000, true, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var data bytes.Buffer
			if err := writeTargetReady(&data, tc.user, tc.system, tc.emit); err != nil {
				t.Fatal(err)
			}
			if !tc.emit && (data.Len() != 9 || data.Bytes()[0] != 1 || binary.LittleEndian.Uint64(data.Bytes()[1:]) != uint64(tc.user+tc.system)) {
				t.Fatalf("legacy frame changed: %x", data.Bytes())
			}
			baseline, err := ReadTargetReady(&data, tc.request)
			if err != nil || data.Len() != 0 || baseline.TotalNs != uint64(tc.user+tc.system) {
				t.Fatalf("baseline=%+v, trailing=%d, err=%v", baseline, data.Len(), err)
			}
			if tc.emit {
				if baseline.UserNs == nil || baseline.SystemNs == nil || *baseline.UserNs != uint64(tc.user) || *baseline.SystemNs != uint64(tc.system) {
					t.Fatalf("incorrect CPU components: %+v", baseline)
				}
			} else if baseline.UserNs != nil || baseline.SystemNs != nil {
				t.Fatalf("legacy helper returned component fields: %+v", baseline)
			}
		})
	}
}

func TestTargetReadyRejectsInvalidFrames(t *testing.T) {
	var wire bytes.Buffer
	if err := writeTargetReady(&wire, 2000, 1000, true); err != nil {
		t.Fatal(err)
	}
	raw := wire.Bytes()
	for _, n := range []int{0, 1, 8, 9, 16} {
		if _, err := ReadTargetReady(bytes.NewReader(raw[:n]), true); err == nil {
			t.Fatalf("accepted truncated frame of size %d", n)
		}
	}
	if _, err := ReadTargetReady(bytes.NewReader(raw), false); err == nil {
		t.Fatal("accepted unsolicited component frame")
	}
	binary.LittleEndian.PutUint64(raw[9:], 4000)
	if _, err := ReadTargetReady(bytes.NewReader(raw), true); err == nil {
		t.Fatal("accepted user baseline exceeding total")
	}
	raw[0] = 42
	if _, err := ReadTargetReady(bytes.NewReader(raw), true); err == nil {
		t.Fatal("accepted unknown version")
	}
	if err := writeTargetReady(io.Discard, -1, 1000, true); err == nil {
		t.Fatal("accepted negative baseline")
	}
	if err := writeTargetReady(io.Discard, math.MaxInt64, 1, true); err == nil {
		t.Fatal("accepted overflowing baseline")
	}
}

func TestCPUTimeLimitMillisPrefersNormalizedRawBudget(t *testing.T) {
	tests := []struct {
		name string
		req  ExecRequest
		want int
	}{
		{
			name: "explicit raw CPU budget",
			req: ExecRequest{
				Limits:         model.Limits{TimeMs: 100},
				CPUTimeLimitMs: 175,
			},
			want: 175,
		},
		{
			name: "legacy public budget",
			req:  ExecRequest{Limits: model.Limits{TimeMs: 100}},
			want: 100,
		},
		{
			name: "minimum",
			req:  ExecRequest{},
			want: 1,
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := cpuTimeLimitMillis(tc.req); got != tc.want {
				t.Fatalf("cpuTimeLimitMillis() = %d, want %d", got, tc.want)
			}
		})
	}
}
