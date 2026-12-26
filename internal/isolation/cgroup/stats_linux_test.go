package cgroup

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
)

func currentCgroupV2(t *testing.T) string {
	t.Helper()
	membership, err := os.ReadFile("/proc/self/cgroup")
	if err != nil {
		t.Skipf("cannot read cgroup membership: %v", err)
	}
	var group string
	for line := range strings.SplitSeq(string(membership), "\n") {
		if path, ok := strings.CutPrefix(line, "0::"); ok {
			group = path
			break
		}
	}
	if !filepath.IsAbs(group) || filepath.Clean(group) != group {
		t.Skip("no visible cgroup v2 membership")
	}

	mounts, err := os.ReadFile("/proc/self/mountinfo")
	if err != nil {
		t.Skipf("cannot read cgroup mounts: %v", err)
	}
	for line := range strings.SplitSeq(string(mounts), "\n") {
		head, _, ok := strings.Cut(line, " - cgroup2 ")
		if !ok {
			continue
		}
		fields := strings.Fields(head)
		if len(fields) < 5 {
			continue
		}
		// A subtree mount exposes paths relative to its own root.
		rel, err := filepath.Rel(unescapeMountInfoPath(fields[3]), group)
		if err != nil || !filepath.IsLocal(rel) {
			continue
		}
		dir := filepath.Join(unescapeMountInfoPath(fields[4]), rel)
		procs, err := os.ReadFile(filepath.Join(dir, "cgroup.procs"))
		if err == nil && slices.Contains(strings.Fields(string(procs)), strconv.Itoa(os.Getpid())) {
			return dir
		}
	}
	t.Skip("no readable cgroup v2 mount lists this process")
	return ""
}

func TestReadStatsLiveCPUTimeSinceNs(t *testing.T) {
	dir := currentCgroupV2(t)
	usage := func() int64 {
		t.Helper()
		body, err := os.ReadFile(filepath.Join(dir, "cpu.stat"))
		if err != nil {
			t.Skipf("cannot read live cpu.stat: %v", err)
		}
		for line := range strings.SplitSeq(string(body), "\n") {
			fields := strings.Fields(line)
			if len(fields) == 2 && fields[0] == "usage_usec" {
				us, err := strconv.ParseInt(fields[1], 10, 64)
				if err != nil || us < 0 {
					t.Fatalf("invalid kernel usage_usec: %q", fields[1])
				}
				return us
			}
		}
		t.Skip("live cpu.stat has no usage_usec")
		return 0
	}

	// Other tasks can share this cgroup. Bracket each sample with kernel
	// reads and make no assumption about how much CPU this test consumed.
	sample := func() Stats {
		t.Helper()
		lo := usage()
		stats, err := ReadStats(dir)
		if errors.Is(err, os.ErrNotExist) || errors.Is(err, os.ErrPermission) {
			t.Skipf("cgroup accounting files unavailable: %v", err)
		}
		if err != nil {
			t.Fatal(err)
		}
		hi := usage()
		if !stats.CPUUsageAvailable || stats.CPUUsageMicros < lo || stats.CPUUsageMicros > hi {
			t.Fatalf("ReadStats usage = (%d, %v), want [%d, %d] us", stats.CPUUsageMicros, stats.CPUUsageAvailable, lo, hi)
		}
		return stats
	}
	start := sample()
	end := sample()
	if end.CPUUsageMicros < start.CPUUsageMicros {
		t.Fatalf("live usage_usec decreased from %d to %d", start.CPUUsageMicros, end.CPUUsageMicros)
	}
	want := uint64(end.CPUUsageMicros-start.CPUUsageMicros) * 1000
	if ns, ok := end.CPUTimeSinceNs(start); !ok || ns != want {
		t.Fatalf("CPUTimeSinceNs() = (%d, %v), want %d ns", ns, ok, want)
	}
	t.Logf("shared cgroup CPU delta: %d ns", want)
}
