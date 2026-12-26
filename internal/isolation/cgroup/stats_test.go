package cgroup

import (
	"math"
	"path/filepath"
	"strings"
	"testing"
)

func TestReadStatsReadsCgroupAccountingFiles(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "memory.current"), "1048576\n")
	writeFile(t, filepath.Join(group, "memory.peak"), "2097152\n")
	writeFile(t, filepath.Join(group, "pids.current"), "3\n")
	writeFile(t, filepath.Join(group, "memory.events"), strings.Join([]string{
		"low 0",
		"high 1",
		"max 2",
		"oom 3",
		"oom_kill 4",
		"oom_group_kill 5",
	}, "\n")+"\n")
	writeFile(t, filepath.Join(group, "pids.events"), "max 6\n")
	writeFile(t, filepath.Join(group, "cpu.stat"), strings.Join([]string{
		"usage_usec 100",
		"user_usec 60",
		"system_usec 40",
		"nr_periods 7",
		"nr_throttled 8",
		"throttled_usec 90",
	}, "\n")+"\n")

	got, err := ReadStats(group)
	if err != nil {
		t.Fatalf("ReadStats() error = %v", err)
	}
	if got.MemoryCurrentBytes != 1048576 {
		t.Fatalf("MemoryCurrentBytes = %d", got.MemoryCurrentBytes)
	}
	if got.MemoryPeakBytes != 2097152 {
		t.Fatalf("MemoryPeakBytes = %d", got.MemoryPeakBytes)
	}
	if got.PidsCurrent != 3 {
		t.Fatalf("PidsCurrent = %d", got.PidsCurrent)
	}
	if !got.CPUUsageAvailable || got.CPUUsageMicros != 100 || got.CPUUserMicros != 60 || got.CPUSystemMicros != 40 {
		t.Fatalf("CPU stats mismatch: %+v", got)
	}
	if got.CPUThrottled != 8 || got.CPUThrottledMicros != 90 {
		t.Fatalf("CPU throttling mismatch: %+v", got)
	}
	if got.OOMEvents() != 12 {
		t.Fatalf("OOMEvents() = %d, want 12", got.OOMEvents())
	}
	if got.MemoryMaxEvents() != 2 {
		t.Fatalf("MemoryMaxEvents() = %d, want 2", got.MemoryMaxEvents())
	}
	if got.PidsMaxEvents() != 6 {
		t.Fatalf("PidsMaxEvents() = %d, want 6", got.PidsMaxEvents())
	}
	if got.CPUThrottleEvents() != 8 {
		t.Fatalf("CPUThrottleEvents() = %d, want 8", got.CPUThrottleEvents())
	}
	if !got.MemoryLimitBreached(2 << 20) {
		t.Fatalf("MemoryLimitBreached() should detect memory events")
	}
	if !got.PidsLimitBreached() {
		t.Fatalf("PidsLimitBreached() should detect pids max events")
	}
}

func TestReadStatsRequiresExplicitNonnegativeCPUUsage(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "memory.current"), "1\n")
	writeFile(t, filepath.Join(group, "pids.current"), "1\n")
	writeFile(t, filepath.Join(group, "memory.events"), "oom 1\n")
	writeFile(t, filepath.Join(group, "pids.events"), "max 1\n")
	for _, tc := range []struct {
		cpuStat string
		wantOK  bool
	}{
		{"usage_usec 0\n", true},
		{"user_usec 42\nsystem_usec 11\n", false},
		{"usage_usec -1\n", false},
		{"", false},
	} {
		writeFile(t, filepath.Join(group, "cpu.stat"), tc.cpuStat)
		stats, err := ReadStats(group)
		if err != nil || stats.CPUUsageAvailable != tc.wantOK || stats.OOMEvents() != 1 || stats.PidsMaxEvents() != 1 {
			t.Fatalf("cpu.stat %q: stats = %+v, error = %v", tc.cpuStat, stats, err)
		}
	}
}

func TestCPUTimeSinceNs(t *testing.T) {
	sample := func(us int64) Stats {
		return Stats{CPUUsageMicros: us, CPUUsageAvailable: true}
	}
	const maxMicros = math.MaxUint64 / 1000
	for _, tc := range []struct {
		name            string
		baseline, usage Stats
		wantNs          uint64
		wantOK          bool
	}{
		{"first poll at baseline", sample(6000), sample(6000), 0, true},
		{"positive delta", sample(6000), sample(6001), 1000, true},
		{"real zero baseline", sample(0), sample(1), 1000, true},
		{"missing baseline", Stats{}, sample(6000), 0, false},
		{"missing final", sample(0), Stats{}, 0, false},
		{"regression", sample(6000), sample(5999), 0, false},
		{"negative baseline", sample(-1), sample(0), 0, false},
		{"negative sample", sample(0), sample(-1), 0, false},
		{"subtract before converting", sample(6000), sample(6000 + maxMicros), maxMicros * 1000, true},
		{"nanosecond overflow", sample(6000), sample(6001 + maxMicros), 0, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if ns, ok := tc.usage.CPUTimeSinceNs(tc.baseline); ns != tc.wantNs || ok != tc.wantOK {
				t.Fatalf("CPUTimeSinceNs() = (%d, %v), want (%d, %v)", ns, ok, tc.wantNs, tc.wantOK)
			}
		})
	}
}

func TestStatsMemoryLimitBreachedUsesCurrentUsageAndEvents(t *testing.T) {
	tests := []struct {
		name       string
		stats      Stats
		limitBytes int64
		want       bool
	}{
		{
			name:       "current over limit",
			stats:      Stats{MemoryCurrentBytes: 65 << 20, MemoryEvents: map[string]int64{}, PidsEvents: map[string]int64{}},
			limitBytes: 64 << 20,
			want:       true,
		},
		{
			name:       "current at limit",
			stats:      Stats{MemoryCurrentBytes: 64 << 20, MemoryEvents: map[string]int64{}, PidsEvents: map[string]int64{}},
			limitBytes: 64 << 20,
			want:       false,
		},
		{
			name:       "memory max event",
			stats:      Stats{MemoryEvents: map[string]int64{"max": 1}, PidsEvents: map[string]int64{}},
			limitBytes: 0,
			want:       true,
		},
		{
			name:       "oom group kill event",
			stats:      Stats{MemoryEvents: map[string]int64{"oom_group_kill": 1}, PidsEvents: map[string]int64{}},
			limitBytes: 0,
			want:       true,
		},
		{
			name:       "below limit",
			stats:      Stats{MemoryCurrentBytes: 32 << 20, MemoryEvents: map[string]int64{}, PidsEvents: map[string]int64{}},
			limitBytes: 64 << 20,
			want:       false,
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if got := tc.stats.MemoryLimitBreached(tc.limitBytes); got != tc.want {
				t.Fatalf("MemoryLimitBreached(%d) = %v, want %v", tc.limitBytes, got, tc.want)
			}
		})
	}
}

func TestStatsPidsLimitBreachedUsesPidsEvents(t *testing.T) {
	if (Stats{PidsEvents: map[string]int64{"max": 1}}).PidsLimitBreached() != true {
		t.Fatalf("PidsLimitBreached() should detect max event")
	}
	if (Stats{PidsEvents: map[string]int64{"max": 0}}).PidsLimitBreached() != false {
		t.Fatalf("PidsLimitBreached() should ignore zero max event")
	}
}

func TestStatsFirstLimitBreachPrioritizesMemoryOverPids(t *testing.T) {
	stats := Stats{
		MemoryEvents: map[string]int64{"oom_kill": 1},
		PidsEvents:   map[string]int64{"max": 1},
	}
	if got := stats.FirstLimitBreach(64 << 20); got != LimitBreachMemory {
		t.Fatalf("FirstLimitBreach() = %q, want %q", got, LimitBreachMemory)
	}

	stats = Stats{
		MemoryEvents: map[string]int64{},
		PidsEvents:   map[string]int64{"max": 1},
	}
	if got := stats.FirstLimitBreach(64 << 20); got != LimitBreachPids {
		t.Fatalf("FirstLimitBreach() = %q, want %q", got, LimitBreachPids)
	}

	stats = Stats{
		MemoryEvents: map[string]int64{},
		PidsEvents:   map[string]int64{},
	}
	if got := stats.FirstLimitBreach(64 << 20); got != LimitBreachNone {
		t.Fatalf("FirstLimitBreach() = %q, want %q", got, LimitBreachNone)
	}
}

func TestReadStatsAllowsMissingMemoryPeak(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "memory.current"), "1\n")
	writeFile(t, filepath.Join(group, "pids.current"), "1\n")
	writeFile(t, filepath.Join(group, "memory.events"), "oom 0\n")
	writeFile(t, filepath.Join(group, "pids.events"), "max 0\n")
	writeFile(t, filepath.Join(group, "cpu.stat"), "usage_usec 1\n")

	got, err := ReadStats(group)
	if err != nil {
		t.Fatalf("ReadStats() error = %v", err)
	}
	if got.MemoryPeakBytes != 0 {
		t.Fatalf("missing memory.peak should leave MemoryPeakBytes at zero, got %d", got.MemoryPeakBytes)
	}
}

func TestReadStatsRejectsMissingRequiredFiles(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "pids.current"), "1\n")
	writeFile(t, filepath.Join(group, "memory.events"), "oom 0\n")
	writeFile(t, filepath.Join(group, "pids.events"), "max 0\n")
	writeFile(t, filepath.Join(group, "cpu.stat"), "usage_usec 1\n")

	_, err := ReadStats(group)
	if err == nil {
		t.Fatalf("ReadStats() error = nil, want missing memory.current rejection")
	}
	if !strings.Contains(err.Error(), "memory.current") {
		t.Fatalf("error %q should mention memory.current", err)
	}
}

func TestReadStatsRejectsMissingPidsEvents(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "memory.current"), "1\n")
	writeFile(t, filepath.Join(group, "pids.current"), "1\n")
	writeFile(t, filepath.Join(group, "memory.events"), "oom 0\n")
	writeFile(t, filepath.Join(group, "cpu.stat"), "usage_usec 1\n")

	_, err := ReadStats(group)
	if err == nil {
		t.Fatalf("ReadStats() error = nil, want missing pids.events rejection")
	}
	if !strings.Contains(err.Error(), "pids.events") {
		t.Fatalf("error %q should mention pids.events", err)
	}
}

func TestReadStatsRejectsMalformedKeyValueFiles(t *testing.T) {
	group := t.TempDir()
	writeFile(t, filepath.Join(group, "memory.current"), "1\n")
	writeFile(t, filepath.Join(group, "pids.current"), "1\n")
	writeFile(t, filepath.Join(group, "memory.events"), "oom nope\n")
	writeFile(t, filepath.Join(group, "pids.events"), "max 0\n")
	writeFile(t, filepath.Join(group, "cpu.stat"), "usage_usec 1\n")

	_, err := ReadStats(group)
	if err == nil {
		t.Fatalf("ReadStats() error = nil, want malformed memory.events rejection")
	}
	if !strings.Contains(err.Error(), "memory.events") {
		t.Fatalf("error %q should mention memory.events", err)
	}
}
