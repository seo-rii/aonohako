package execute

import (
	"bytes"
	"math"
	"strconv"

	"aonohako/internal/model"
)

// In /proc/<pid>/stat, field 2 (comm) may itself contain spaces and closing parentheses.
func procStatMinorFaults(raw []byte) *uint64 {
	end := bytes.LastIndexByte(raw, ')')
	if end < 0 {
		return nil
	}
	fields := bytes.Fields(raw[end+1:])
	// wait4 on this PID includes usage of children it has reaped. Match
	// that scope at the baseline using both minflt (10) and cminflt (11).
	const minflt = 10 - 3 // fields[0] is the process state (field 3).
	const cminflt = minflt + 1
	if len(fields) <= cminflt {
		return nil
	}
	faults, err := strconv.ParseUint(string(fields[minflt]), 10, 64)
	if err != nil {
		return nil
	}
	children, err := strconv.ParseUint(string(fields[cminflt]), 10, 64)
	if err != nil || children > math.MaxUint64-faults {
		return nil
	}
	total := faults + children
	return &total
}

// A valid statm sample reports file and shmem pages in the shared column.
// A zero-sized address space can be observed after exit and has no RSS sample.
func updateAnonRSSPeak(peak *int64, vmPages, residentPages int64, sharedField string, pageKB int64) *int64 {
	sharedPages, err := strconv.ParseInt(sharedField, 10, 64)
	if err != nil || vmPages <= 0 || sharedPages < 0 || residentPages < sharedPages {
		return peak
	}
	anonPages := residentPages - sharedPages
	if anonPages > math.MaxInt64/pageKB {
		return peak
	}
	if peak == nil {
		peak = new(int64)
	}
	*peak = max(*peak, anonPages*pageKB)
	return peak
}

func recordWaitMinorFaults(accounting *model.CPUAccounting, minflt int64) {
	if minflt < 0 {
		return
	}
	total := uint64(minflt)
	accounting.WaitMinorFaults = &total
	if baseline := accounting.MinorFaultsBaseline; baseline != nil && total >= *baseline {
		delta := total - *baseline
		accounting.WaitTargetMinorFaults = &delta
	}
}
