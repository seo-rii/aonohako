package api

import (
	"io/fs"
	"slices"
	"strconv"
	"strings"

	"aonohako/internal/model"
)

// Linux affinity is per thread. An embedded helper may be launched by any Go
// thread, so the mask of the thread serving discovery alone is insufficient.
func workerClockProfile(proc fs.FS) string {
	threads, err := fs.ReadDir(proc, "self/task")
	if err != nil || len(threads) == 0 {
		return ""
	}
	cpu := ""
	for _, thread := range threads {
		data, err := fs.ReadFile(proc, "self/task/"+thread.Name()+"/status")
		if err != nil {
			return ""
		}
		mask := procField(string(data), "Cpus_allowed_list")
		if _, err := strconv.ParseUint(mask, 10, 31); err != nil || (cpu != "" && mask != cpu) {
			return ""
		}
		cpu = mask
	}

	info, err := fs.ReadFile(proc, "cpuinfo")
	if err != nil {
		return ""
	}
	found := false
	for entry := range strings.SplitSeq(strings.TrimSpace(string(info)), "\n\n") {
		id := procField(entry, "processor")
		if _, err := strconv.ParseUint(id, 10, 31); err != nil ||
			procField(entry, "vendor_id") != "AuthenticAMD" || procField(entry, "model name") != "AMD EPYC 7B13" {
			return ""
		}
		found = found || id == cpu
	}
	again, err := fs.ReadDir(proc, "self/task")
	if !found || err != nil || !slices.EqualFunc(threads, again, func(a, b fs.DirEntry) bool { return a.Name() == b.Name() }) {
		return ""
	}
	return model.Milan7B13PinnedProfile
}

func procField(record, field string) string {
	value := ""
	for line := range strings.Lines(record) {
		key, text, ok := strings.Cut(line, ":")
		if !ok || strings.TrimSpace(key) != field {
			continue
		}
		if value != "" || strings.TrimSpace(text) == "" {
			return ""
		}
		value = strings.TrimSpace(text)
	}
	return value
}
