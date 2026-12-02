package execute

import (
	"math"
	"testing"

	"aonohako/internal/model"
)

func TestProcStatMinorFaults(t *testing.T) {
	for _, raw := range []string{
		"", "missing comm", "42 (a) S 1",
		"42 (a) S 1 2 3 4 5 6 -1 4",
		"42 (a) S 1 2 3 4 5 6 ? 4",
		"42 (a) S 1 2 3 4 5 6 8",
		"42 (a) S 1 2 3 4 5 6 8 -1",
		"42 (a) S 1 2 3 4 5 6 18446744073709551615 1",
	} {
		if got := procStatMinorFaults([]byte(raw)); got != nil {
			t.Fatalf("invalid stat %q returned %d", raw, *got)
		}
	}
	for _, tc := range []struct {
		raw  string
		want uint64
	}{
		{"42 (name with ) inside) S 1 2 3 4 5 6 71 82 93", 153},
		{"42 (empty) S 1 2 3 4 5 6 0 0", 0},
		{"42 (exact limit) S 1 2 3 4 5 6 18446744073709551614 1", math.MaxUint64},
	} {
		if got := procStatMinorFaults([]byte(tc.raw)); got == nil || *got != tc.want {
			t.Fatalf("minor faults in %q = %v, want %d", tc.raw, got, tc.want)
		}
	}
}

func TestSampledAnonRSSPeak(t *testing.T) {
	for _, tc := range []struct {
		vm, resident int64
		shared       string
	}{
		{0, 0, "0"}, // Exited before the first watchdog observation.
		{100, 3, "4"}, {100, 3, ""}, {100, 3, "-1"}, {100, -1, "0"},
		{math.MaxInt64, math.MaxInt64, "0"},
	} {
		if got := updateAnonRSSPeak(nil, tc.vm, tc.resident, tc.shared, 4); got != nil {
			t.Fatalf("invalid sample %+v returned %d", tc, *got)
		}
	}
	peak := updateAnonRSSPeak(nil, 12, 10, "10", 4)
	if peak == nil || *peak != 0 {
		t.Fatalf("fully file-backed RSS should report a measured zero, got %v", peak)
	}
	peak = updateAnonRSSPeak(peak, 12, 10, "2", 4)
	peak = updateAnonRSSPeak(peak, 12, 3, "1", 4)
	peak = updateAnonRSSPeak(peak, 0, 0, "0", 4)
	if *peak != 32 {
		t.Fatalf("anonymous RSS peak = %d KiB, want 32", *peak)
	}
}

func TestWaitMinorFaults(t *testing.T) {
	baseline := uint64(17)
	for _, tc := range []struct {
		name      string
		baseline  *uint64
		wait      int64
		wantDelta bool
		delta     uint64
	}{
		{"lifetime only", nil, 0, false, 0},
		{"no wait", &baseline, -1, false, 0},
		{"counter regression", &baseline, 16, false, 0},
		{"equal", &baseline, 17, true, 0},
		{"after exec", &baseline, 42, true, 25},
	} {
		t.Run(tc.name, func(t *testing.T) {
			accounting := model.CPUAccounting{MinorFaultsBaseline: tc.baseline}
			recordWaitMinorFaults(&accounting, tc.wait)
			got := accounting.WaitMinorFaults
			if (got != nil) != (tc.wait >= 0) || got != nil && *got != uint64(tc.wait) {
				t.Fatalf("raw minflt = %v, wait = %d", got, tc.wait)
			}
			got = accounting.WaitTargetMinorFaults
			if (got != nil) != tc.wantDelta || got != nil && *got != tc.delta {
				t.Fatalf("target minflt = %v, want delta %d (available %t)", got, tc.delta, tc.wantDelta)
			}
		})
	}
}
