package durante

import (
	"aonohako/internal/cpupolicy"
	"bytes"
	"encoding/json"
	"errors"
	"math"
	"reflect"
	"regexp"
	"strconv"
	"strings"
)

const (
	maxProcesses  = 256
	maxFileBytes  = 1 << 20
	maxTotalBytes = 16 << 20
	maxEvents     = 4096
	maxLineBytes  = 3072
)

var reportName = regexp.MustCompile(`^process-([1-9][0-9]*)\.jsonl$`)
var segmentSuffix = regexp.MustCompile(`^[0-9]+$`)

type event struct {
	Schema                 int     `json:"schema"`
	ClientVersion          int     `json:"client_version"`
	Authority              string  `json:"authority"`
	Metric                 string  `json:"metric"`
	PID                    int     `json:"pid"`
	Segment                string  `json:"segment"`
	Seq                    uint64  `json:"seq"`
	Event                  string  `json:"event"`
	SDKVersion             string  `json:"sdk_version"`
	Origin                 string  `json:"origin"`
	ParentPID              uint64  `json:"parent_pid"`
	ParentSegment          string  `json:"parent_segment"`
	REPEnabled             bool    `json:"rep_bytes_enabled"`
	ChildPID               uint64  `json:"child_pid"`
	Syscall                uint64  `json:"syscall"`
	Supported              bool    `json:"supported"`
	Result                 int64   `json:"result"`
	Instructions           uint64  `json:"instructions"`
	REPBytes               uint64  `json:"rep_bytes"`
	REPEntries             uint64  `json:"rep_entries"`
	UnsupportedREPEntries  uint64  `json:"unsupported_rep_entries"`
	Signals                uint64  `json:"signals_observed"`
	Valid                  bool    `json:"valid"`
	AccountingError        bool    `json:"accounting_error"`
	ThreadsStarted         uint64  `json:"threads_started"`
	ThreadsFinished        uint64  `json:"threads_finished"`
	ThreadsComplete        bool    `json:"threads_complete"`
	Quality                string  `json:"quality"`
	ExitSeen               bool    `json:"app_exit_seen"`
	ExitCode               uint64  `json:"app_exit_code"`
	REPBreakdownVersion    *uint64 `json:"rep_breakdown_version,omitempty"`
	REPMOVSBytes           *uint64 `json:"rep_movs_bytes,omitempty"`
	REPSTOSBytes           *uint64 `json:"rep_stos_bytes,omitempty"`
	REPMOVSEntries         *uint64 `json:"rep_movs_entries,omitempty"`
	REPSTOSEntries         *uint64 `json:"rep_stos_entries,omitempty"`
	CPUPolicyVersion       *uint64 `json:"cpu_policy_version,omitempty"`
	CPUPolicy              *string `json:"cpu_policy,omitempty"`
	CPUFeature             *string `json:"feature,omitempty"`
	CPUIDProfileVersion    *uint64 `json:"cpuid_profile_version,omitempty"`
	CPUIDProfile           *string `json:"cpuid_profile,omitempty"`
	MeterProtectionVersion *uint64 `json:"meter_protection_version,omitempty"`
	LatencyBoundVersion    *uint64 `json:"latency_bound_version,omitempty"`
	LatencyBoundX16        *uint64 `json:"latency_bound_x16,omitempty"`

	MemoryOperandBytesVersion *uint64 `json:"memory_operand_bytes_version,omitempty"`
	MemoryOperandBytes        *uint64 `json:"memory_operand_bytes,omitempty"`
	LocalityVersion           *uint64 `json:"locality_version,omitempty"`
	LocalitySerialPairs       *uint64 `json:"locality_serial_pairs,omitempty"`
	LocalitySerialFar         *uint64 `json:"locality_serial_far,omitempty"`
	LocalityParallelPairs     *uint64 `json:"locality_parallel_pairs,omitempty"`
	LocalityParallelFar       *uint64 `json:"locality_parallel_far,omitempty"`
	ActivityVersion           *uint64 `json:"activity_version,omitempty"`
	ActivityBlocks            *uint64 `json:"activity_blocks,omitempty"`
	ActivityBranchPairs       *uint64 `json:"activity_branch_pairs,omitempty"`
	ActivityChanges           *uint64 `json:"activity_changes,omitempty"`
	ActivityPeriodicChanges   *uint64 `json:"activity_periodic_changes,omitempty"`
	ActivityWriteEvictions    *uint64 `json:"activity_write_evictions,omitempty"`
	ActivityLoadDelayX4       *uint64 `json:"activity_load_delay_x4,omitempty"`
	ActivityOverlappedDivides *uint64 `json:"activity_overlapped_divides,omitempty"`
	ActivityBoundedHops       *uint64 `json:"activity_bounded_hops,omitempty"`
	ActivityDivides           *uint64 `json:"activity_divides,omitempty"`
	ActivityIndirect          *uint64 `json:"activity_indirect,omitempty"`
	ActivityExcessX4          *uint64 `json:"activity_excess_x4,omitempty"`
	ActivityAddresses         *uint64 `json:"activity_addresses,omitempty"`
	ActivityRegions           *uint64 `json:"activity_regions,omitempty"`
	ActivityPressureX128      *uint64 `json:"activity_pressure_x128,omitempty"`

	REPLocalityVersion         *uint64 `json:"rep_locality_version,omitempty"`
	REPLocalityMOVSWideBytes   *uint64 `json:"rep_locality_movs_wide_bytes,omitempty"`
	REPLocalityMOVSStreamBytes *uint64 `json:"rep_locality_movs_stream_bytes,omitempty"`
	REPLocalitySTOSWideBytes   *uint64 `json:"rep_locality_stos_wide_bytes,omitempty"`
	REPLocalitySTOSStreamBytes *uint64 `json:"rep_locality_stos_stream_bytes,omitempty"`
}

func (row *event) hasActivityCounts() bool {
	return row.ActivityBlocks != nil || row.ActivityBranchPairs != nil || row.ActivityChanges != nil ||
		row.ActivityPeriodicChanges != nil || row.ActivityWriteEvictions != nil || row.ActivityLoadDelayX4 != nil ||
		row.ActivityOverlappedDivides != nil || row.ActivityBoundedHops != nil || row.ActivityDivides != nil ||
		row.ActivityIndirect != nil || row.ActivityExcessX4 != nil || row.ActivityAddresses != nil ||
		row.ActivityRegions != nil || row.ActivityPressureX128 != nil
}

func (row *event) hasREPLocalityCounts() bool {
	return row.REPLocalityMOVSWideBytes != nil || row.REPLocalityMOVSStreamBytes != nil ||
		row.REPLocalitySTOSWideBytes != nil || row.REPLocalitySTOSStreamBytes != nil
}

// Use the event tags as the single list of known scalar fields. Decoding
// directly into a Go struct would also accept case-insensitive aliases.
// For example, REP_BYTES could overwrite the real rep_bytes counter.
var eventFieldIndex = func() map[string]int {
	t := reflect.TypeFor[event]()
	index := make(map[string]int, t.NumField())
	for i := 0; i < t.NumField(); i++ {
		key, _, _ := strings.Cut(t.Field(i).Tag.Get("json"), ",")
		index[key] = i
	}
	return index
}()

// Every known field must have its declared scalar type, even where it
// is optional. Parse numeric tokens directly to keep the full uint64 range.
func setEventField(dst reflect.Value, raw []byte, counters *[]uint64) bool {
	if dst.Kind() == reflect.Pointer {
		// A v15 terminal carries 26 optional counters. Allocate their
		// storage in small groups, leaving absent counters nil and
		// allocating no counter storage for events without them.
		if dst.Type() == reflect.TypeFor[*uint64]() {
			if len(*counters) == 0 {
				*counters = make([]uint64, 8)
			}
			dst.Set(reflect.ValueOf(&(*counters)[0]))
			*counters = (*counters)[1:]
		} else {
			dst.Set(reflect.New(dst.Type().Elem()))
		}
		dst = dst.Elem()
	}
	switch dst.Kind() {
	case reflect.String:
		s, ok := eventString(raw)
		dst.SetString(string(s))
		return ok
	case reflect.Bool:
		switch string(raw) {
		case "true":
			dst.SetBool(true)
		case "false":
			dst.SetBool(false)
		default:
			return false
		}
		return true
	case reflect.Uint64:
		n, err := strconv.ParseUint(string(raw), 10, 64)
		dst.SetUint(n)
		return err == nil
	case reflect.Int: // Nonnegative schema, version and current PID.
		n, err := strconv.ParseUint(string(raw), 10, strconv.IntSize-1)
		dst.SetInt(int64(n))
		return err == nil
	case reflect.Int64: // Signed result. The upstream collectors parse -0 as a float.
		n, err := strconv.ParseInt(string(raw), 10, 64)
		dst.SetInt(n)
		return err == nil && string(raw) != "-0"
	}
	return false
}

func eventString(raw []byte) ([]byte, bool) {
	if len(raw) < 2 || raw[0] != '"' {
		return nil, false
	}
	if bytes.IndexByte(raw, '\\') < 0 {
		return raw[1 : len(raw)-1], true
	}
	// Decode escaped keys too, before checking for duplicates.
	var value string
	if err := json.Unmarshal(raw, &value); err != nil {
		return nil, false
	}
	return []byte(value), true
}

// ValidJSONText has checked the whole line. Outside a quoted string,
// only JSON whitespace can occur at or below the ASCII space byte.
func skipEventSpace(input []byte) []byte {
	for len(input) > 0 && input[0] <= ' ' {
		input = input[1:]
	}
	return input
}

// Retain the exact spelling of each scalar. Only strings can contain
// commas. Leave rest at the next delimiter or the end of the object.
func eventScalar(input []byte) (raw, rest []byte, err error) {
	input = skipEventSpace(input)
	if len(input) == 0 {
		return nil, nil, errors.New("missing report scalar")
	}
	switch input[0] {
	case '{', '[':
		return nil, nil, errors.New("non-scalar report field")
	case '"':
		for i := 1; i < len(input); i++ {
			n := bytes.IndexByte(input[i:], '"')
			if n < 0 {
				break
			}
			i += n
			// An odd run of backslashes escapes this quote.
			start := i
			for input[start-1] == '\\' {
				start--
			}
			if (i-start)%2 == 0 {
				return input[:i+1], skipEventSpace(input[i+1:]), nil
			}
		}
		return nil, nil, errors.New("unterminated report string")
	}
	end := bytes.IndexByte(input, ',')
	if end < 0 {
		end = len(input)
	}
	raw = input[:end]
	for len(raw) > 0 && raw[len(raw)-1] <= ' ' {
		raw = raw[:len(raw)-1]
	}
	return raw, input[end:], nil
}

// The token has already passed JSON syntax checks. A long integer part
// followed by a negative exponent can exceed ParseFloat's decimal buffer
// before scaling. Move the decimal point first. The binary64 overflow
// midpoint is itself a 309-digit integer, so the fractional tail cannot
// affect which side of that boundary the absolute value falls on.
func finiteEventNumber(raw []byte) bool {
	if len(raw) > 309 {
		digits := bytes.TrimPrefix(raw, []byte("-"))
		if e := bytes.IndexAny(digits, "eE"); e >= 0 && digits[e+1] == '-' {
			whole, _, _ := bytes.Cut(digits[:e], []byte("."))
			shift, err := strconv.ParseUint(string(digits[e+2:]), 10, 64)
			if err != nil || shift >= uint64(len(whole)) {
				return true
			}
			raw = whole[:len(whole)-int(shift)]
		}
	}
	_, err := strconv.ParseFloat(string(raw), 64)
	return err == nil
}

func decodeEvent(data []byte) (event, error) {
	var row event
	if bytes.IndexByte(data, '\r') >= 0 || !ValidJSONText(data) {
		return row, errors.New("invalid report JSON or line ending")
	}
	data = bytes.TrimSpace(data)
	if len(data) < 2 || data[0] != '{' {
		return row, errors.New("invalid report object")
	}

	// Known fields have a dense index. Only extensions need a map per
	// record. The same presence check covers both kinds of fields.
	known := make([]bool, len(eventFieldIndex))
	extensions := map[string]bool{}
	present := func(keys ...string) bool {
		for _, key := range keys {
			if i, ok := eventFieldIndex[key]; ok {
				if !known[i] {
					return false
				}
			} else if !extensions[key] {
				return false
			}
		}
		return true
	}
	dst := reflect.ValueOf(&row).Elem()
	var counters []uint64
	data = bytes.TrimSpace(data[1 : len(data)-1])
	for len(data) > 0 {
		name, rest, err := eventScalar(data)
		key, ok := eventString(name)
		if err != nil || !ok {
			return row, errors.New("invalid report key")
		}
		// JSON syntax guarantees a colon after a key, then one value
		// followed by a comma or the end of this object.
		value, rest, err := eventScalar(rest[1:])
		if err != nil {
			return row, err
		}
		data = rest
		if len(data) != 0 {
			data = data[1:]
		}
		if i, ok := eventFieldIndex[string(key)]; ok {
			if known[i] {
				return row, errors.New("duplicate report key")
			}
			known[i] = true
			if !setEventField(dst.Field(i), value, &counters) {
				return row, errors.New("invalid report field type: " + string(key))
			}
			continue
		}
		if extensions[string(key)] {
			return row, errors.New("duplicate report key")
		}
		extensions[string(key)] = true
		if value[0] == '-' || ('0' <= value[0] && value[0] <= '9') {
			// Unknown scalars are allowed, but a number must still fit f64.
			if !finiteEventNumber(value) {
				return row, errors.New("nonfinite report number")
			}
		}
	}
	if row.REPBreakdownVersion != nil && *row.REPBreakdownVersion != 1 {
		return row, errors.New("unsupported REP breakdown version")
	}
	if row.LatencyBoundVersion != nil && (row.Event != "start" || *row.LatencyBoundVersion != 1) {
		return row, errors.New("invalid latency bound capability")
	}
	if row.LatencyBoundX16 != nil && row.Event != "end" && row.Event != "exec_attempt" {
		return row, errors.New("latency bound outside terminal")
	}
	if row.MemoryOperandBytesVersion != nil && (row.Event != "start" || *row.MemoryOperandBytesVersion != 1 || row.LatencyBoundVersion == nil) {
		return row, errors.New("invalid memory operand bytes capability")
	}
	if row.MemoryOperandBytes != nil && row.Event != "end" && row.Event != "exec_attempt" {
		return row, errors.New("memory operand bytes outside terminal")
	}
	if row.MeterProtectionVersion != nil && (row.Event != "start" || *row.MeterProtectionVersion != 1) {
		return row, errors.New("invalid meter protection capability")
	}
	// The only event that can carry a vector is an integrity violation,
	// which always makes the run unavailable.
	if present("vector") || row.Event == "integrity_violation" {
		return row, errors.New("integrity violation or unexpected vector")
	}
	if row.LocalityVersion != nil && (row.Event != "start" || *row.LocalityVersion != 1 || row.LatencyBoundVersion != nil || row.MeterProtectionVersion != nil) {
		return row, errors.New("invalid locality capability")
	}
	if row.Event != "end" && row.Event != "exec_attempt" &&
		(row.LocalitySerialPairs != nil || row.LocalitySerialFar != nil || row.LocalityParallelPairs != nil || row.LocalityParallelFar != nil) {
		return row, errors.New("locality counts outside terminal")
	}
	if v := row.ActivityVersion; v != nil && (row.Event != "start" || (*v != 1 && *v != 2) || row.LocalityVersion == nil) {
		return row, errors.New("invalid activity capability")
	}
	if row.Event != "end" && row.Event != "exec_attempt" && row.hasActivityCounts() {
		return row, errors.New("activity counts outside terminal")
	}
	if row.REPLocalityVersion != nil && (row.Event != "start" || *row.REPLocalityVersion != 1 ||
		row.ActivityVersion == nil || !row.REPEnabled || row.REPBreakdownVersion == nil) {
		return row, errors.New("invalid REP locality capability")
	}
	if row.Event != "end" && row.Event != "exec_attempt" && row.hasREPLocalityCounts() {
		return row, errors.New("REP locality counts outside terminal")
	}
	if _, err := eventCPUPolicy(row); err != nil {
		return row, err
	}
	if _, err := eventCPUIDProfile(row); err != nil {
		return row, err
	}
	var complete bool
	switch row.Event {
	case "start":
		complete = present("sdk_version", "origin", "parent_pid", "parent_segment", "rep_bytes_enabled")
	case "spawn":
		complete = present("child_pid", "syscall", "supported")
	case "exec_failed":
		complete = present("syscall", "result")
	case "cpu_feature_violation":
		complete = present("feature")
	case "exec_attempt", "end":
		totals := present("instructions", "rep_bytes", "rep_entries", "unsupported_rep_entries", "signals_observed",
			"valid", "accounting_error", "threads_started", "threads_finished", "threads_complete",
			"quality", "app_exit_code")
		if row.Event == "exec_attempt" {
			// exec_failed discards the provisional counts. A new image
			// selects them, so terminalCounters must reject a missing
			// value even when the field's zero value would be legal.
			row.Valid = row.Valid && totals
			complete = true
		} else {
			complete = totals && present("app_exit_seen")
		}
	default:
		return row, errors.New("unsupported lifecycle event")
	}
	if !complete || !present("schema", "client_version", "authority", "metric", "pid", "segment", "seq", "event") {
		return row, errors.New("missing report field")
	}
	return row, nil
}

func validPID[T int | uint64](pid T) bool { return pid > 0 && pid <= math.MaxInt32 }

func eventCPUPolicy(row event) (string, error) {
	if row.CPUFeature != nil && row.Event != "cpu_feature_violation" {
		return "", errors.New("CPU feature outside violation")
	}
	if row.CPUPolicyVersion == nil && row.CPUPolicy == nil {
		return "", nil
	}
	if row.Event != "start" || row.CPUPolicyVersion == nil || row.CPUPolicy == nil || *row.CPUPolicyVersion != 1 {
		return "", errors.New("invalid CPU policy capability")
	}
	switch *row.CPUPolicy {
	case "avx", "simd", "avx,simd":
		return *row.CPUPolicy, nil
	default:
		return "", errors.New("invalid CPU policy")
	}
}

// CPUID profiles reported by the client. Absent means host CPUID was visible.
const (
	CPUIDProfileX8664V1 = "x86-64-v1"
	CPUIDProfileX8664V2 = "x86-64-v2"
)

// ValidCPUIDProfile accepts only profiles the vendored client implements.
func ValidCPUIDProfile(profile string) bool {
	return profile == CPUIDProfileX8664V1 || profile == CPUIDProfileX8664V2
}

func eventCPUIDProfile(row event) (string, error) {
	if row.CPUIDProfileVersion == nil && row.CPUIDProfile == nil {
		return "", nil
	}
	if row.Event != "start" || row.CPUIDProfileVersion == nil || row.CPUIDProfile == nil || *row.CPUIDProfileVersion != 1 {
		return "", errors.New("invalid CPUID profile capability")
	}
	if !ValidCPUIDProfile(*row.CPUIDProfile) {
		return "", errors.New("invalid CPUID profile")
	}
	return *row.CPUIDProfile, nil
}

type lineage struct {
	parent  int
	segment string
}

func terminalCounters(row event, isExec, repEnabled bool) ([5]uint64, error) {
	counts := [5]uint64{row.Instructions, row.REPBytes, row.REPEntries, row.UnsupportedREPEntries, row.Signals}
	if !row.Valid || row.AccountingError || row.ThreadsStarted == 0 || row.ThreadsStarted != row.ThreadsFinished || !row.ThreadsComplete || row.Instructions == 0 {
		return counts, errors.New("incomplete terminal accounting")
	}
	expectedQuality := "uninterrupted"
	if row.Signals != 0 {
		expectedQuality = "signals_observed"
	}
	if row.Quality != expectedQuality {
		return counts, errors.New("signal quality mismatch")
	}
	if !repEnabled && (row.REPBytes != 0 || row.REPEntries != 0 || row.UnsupportedREPEntries != 0) {
		return counts, errors.New("REP counters without REP mode")
	}
	if row.REPBytes != 0 && row.REPEntries == 0 {
		return counts, errors.New("REP bytes without REP entries")
	}
	if row.ExitCode > 255 || (!isExec && !row.ExitSeen) {
		return counts, errors.New("application exit unavailable")
	}
	return counts, nil
}

func terminalREPBreakdown(row event, enabled, advertised bool) (*REPBreakdown, error) {
	fields := [4]*uint64{row.REPMOVSBytes, row.REPSTOSBytes, row.REPMOVSEntries, row.REPSTOSEntries}
	for _, field := range fields {
		if (field != nil) != advertised {
			return nil, errors.New("REP breakdown fields do not match advertised capability")
		}
	}
	if !advertised {
		return nil, nil
	}
	breakdown := REPBreakdown{Version: 1, MOVSBytes: *fields[0], STOSBytes: *fields[1], MOVSEntries: *fields[2], STOSEntries: *fields[3]}
	if !breakdown.validFor(row.REPBytes, row.REPEntries, enabled) {
		return nil, errors.New("REP breakdown partition mismatch")
	}
	return &breakdown, nil
}

// Only selected checkpoints contribute. A failed exec resumes the old image
// and its next terminal includes work performed before the attempt.
func (totals *Locality) addTerminal(row event) error {
	counts := [4]*uint64{row.LocalitySerialPairs, row.LocalitySerialFar, row.LocalityParallelPairs, row.LocalityParallelFar}
	for _, count := range counts {
		if (count != nil) != (totals != nil) {
			return errors.New("locality counts do not match advertised capability")
		}
	}
	if totals == nil {
		return nil
	}
	if *row.LocalitySerialFar > *row.LocalitySerialPairs || *row.LocalityParallelFar > *row.LocalityParallelPairs {
		return errors.New("locality far count exceeds pair count")
	}
	for i, total := range [4]*uint64{&totals.SerialPairs, &totals.SerialFar, &totals.ParallelPairs, &totals.ParallelFar} {
		if *counts[i] > math.MaxUint64-*total {
			return errors.New("locality aggregate overflow")
		}
		*total += *counts[i]
	}
	return nil
}

type sampleCount struct{ raw, value, total *uint64 }

// Keep each image's values alongside the tentative sum so an invalid
// checkpoint cannot hide behind the other images' counters.
func addSampleCounts(group string, fields []sampleCount) error {
	for _, field := range fields {
		if field.raw == nil {
			return errors.New("missing " + group + " count")
		}
		if *field.raw > math.MaxUint64-*field.total {
			return errors.New(group + " aggregate overflow")
		}
		*field.value = *field.raw
		*field.total += *field.raw
	}
	return nil
}

func (totals *Activity) addTerminal(row *event) error {
	if totals == nil {
		if row.hasActivityCounts() {
			return errors.New("activity counts without advertised capability")
		}
		return nil
	}
	sample := Activity{Version: totals.Version, PeriodicChanges: row.ActivityPeriodicChanges,
		WriteEvictions: row.ActivityWriteEvictions, LoadDelayX4: row.ActivityLoadDelayX4,
		OverlappedDivides: row.ActivityOverlappedDivides, BoundedHops: row.ActivityBoundedHops}
	sum := *totals
	if err := addSampleCounts("activity", []sampleCount{
		{row.ActivityBlocks, &sample.Blocks, &sum.Blocks},
		{row.ActivityBranchPairs, &sample.BranchPairs, &sum.BranchPairs},
		{row.ActivityChanges, &sample.Changes, &sum.Changes},
		{row.ActivityDivides, &sample.Divides, &sum.Divides},
		{row.ActivityIndirect, &sample.Indirect, &sum.Indirect},
		{row.ActivityExcessX4, &sample.ExcessX4, &sum.ExcessX4},
		{row.ActivityAddresses, &sample.Addresses, &sum.Addresses},
		{row.ActivityRegions, &sample.Regions, &sum.Regions},
		{row.ActivityPressureX128, &sample.PressureX128, &sum.PressureX128},
	}); err != nil {
		return err
	}
	if row.LocalitySerialFar == nil || !sample.validFor(*row.LocalitySerialFar) {
		return errors.New("invalid terminal activity counts")
	}
	if sample.Version == 2 {
		// Load delay can overflow even when the block count fits. Keep
		// tentative sums separate from both the input and prior totals.
		for _, field := range []struct {
			value *uint64
			total **uint64
		}{
			{sample.PeriodicChanges, &sum.PeriodicChanges},
			{sample.WriteEvictions, &sum.WriteEvictions},
			{sample.LoadDelayX4, &sum.LoadDelayX4},
			{sample.OverlappedDivides, &sum.OverlappedDivides},
			{sample.BoundedHops, &sum.BoundedHops},
		} {
			n := *field.value
			if prior := *field.total; prior != nil {
				if n > math.MaxUint64-*prior {
					return errors.New("activity aggregate overflow")
				}
				n += *prior
			}
			*field.total = &n
		}
	}
	*totals = sum
	return nil
}

func (totals *REPLocality) addTerminal(row *event, breakdown *REPBreakdown) error {
	if totals == nil {
		if row.hasREPLocalityCounts() {
			return errors.New("REP locality counts without advertised capability")
		}
		return nil
	}
	sample := REPLocality{Version: 1}
	sum := *totals
	if err := addSampleCounts("REP locality", []sampleCount{
		{row.REPLocalityMOVSWideBytes, &sample.MOVSWideBytes, &sum.MOVSWideBytes},
		{row.REPLocalityMOVSStreamBytes, &sample.MOVSStreamBytes, &sum.MOVSStreamBytes},
		{row.REPLocalitySTOSWideBytes, &sample.STOSWideBytes, &sum.STOSWideBytes},
		{row.REPLocalitySTOSStreamBytes, &sample.STOSStreamBytes, &sum.STOSStreamBytes},
	}); err != nil {
		return err
	}
	if !sample.validFor(breakdown) {
		return errors.New("invalid terminal REP locality counts")
	}
	*totals = sum
	return nil
}

func nativeCPUStartupPolicy(streams map[int][]event, rootPID int) ([]cpupolicy.Feature, string, error) {
	if !validPID(rootPID) || len(streams) == 0 || len(streams) > maxProcesses {
		return nil, "", errors.New("root PID or process count invalid")
	}
	rootRows := streams[rootPID]
	if len(rootRows) == 0 {
		return nil, "", errors.New("root process report missing")
	}
	root := rootRows[0]
	prefix := strconv.Itoa(rootPID) + "-"
	if root.Event != "start" || root.Schema != 1 || root.ClientVersion != 1 || root.Metric != Metric || root.Authority != Authority ||
		root.PID != rootPID || root.Seq != 1 || root.SDKVersion != "11.3.0" ||
		!strings.HasPrefix(root.Segment, prefix) || !segmentSuffix.MatchString(strings.TrimPrefix(root.Segment, prefix)) ||
		root.Origin != "initial" || root.ParentPID != 0 || root.ParentSegment != "" {
		return nil, "", errors.New("invalid root start metadata")
	}
	// Inspect every start before a violation can return early. An incomplete
	// violating image must not hide mismatched policies in another process.
	// Every image must also observe the same virtual processor: a host-visible
	// image would reintroduce processor-dependent dispatch into the total.
	policy, policyKnown := "", false
	cpuid, cpuidKnown := "", false
	for _, rows := range streams {
		for _, row := range rows {
			current, err := eventCPUPolicy(row)
			if err != nil {
				return nil, "", err
			}
			profile, err := eventCPUIDProfile(row)
			if err != nil {
				return nil, "", err
			}
			if row.Event == "start" {
				if policyKnown && current != policy {
					return nil, "", errors.New("mixed CPU policies")
				}
				policy, policyKnown = current, true
				if cpuidKnown && profile != cpuid {
					return nil, "", errors.New("mixed CPUID profiles")
				}
				cpuid, cpuidKnown = profile, true
			}
		}
	}
	var features []cpupolicy.Feature
	if policy != "" {
		for _, feature := range strings.Split(policy, ",") {
			features = append(features, cpupolicy.Feature(feature))
		}
	}
	return features, cpuid, nil
}

func aggregate(streams map[int][]event, rootPID int) (report Report, err error) {
	features, cpuid, err := nativeCPUStartupPolicy(streams, rootPID)
	if err != nil {
		return Report{}, err
	}
	// Keep only locally validated startup metadata when a later guest fault
	// makes totals unavailable. It never survives JSON serialization.
	defer func() { report.nativeCPUFeatures = append([]cpupolicy.Feature(nil), features...) }()
	policy := ""
	for _, feature := range features {
		if policy != "" {
			policy += ","
		}
		policy += string(feature)
	}
	segments := map[string]bool{}
	processes := map[int]lineage{}
	edges := map[int]lineage{}
	var totals [5]uint64
	breakdownTotals := REPBreakdown{Version: 1}
	var protection *MeterProtection
	if streams[rootPID][0].MeterProtectionVersion != nil {
		protection = &MeterProtection{Version: 1}
	}
	var latency *LatencyBound
	if streams[rootPID][0].LatencyBoundVersion != nil {
		latency = &LatencyBound{Version: 1}
	}
	var operandBytes *MemoryOperandBytes
	if streams[rootPID][0].MemoryOperandBytesVersion != nil {
		operandBytes = &MemoryOperandBytes{Version: 1}
	}
	var locality *Locality
	if streams[rootPID][0].LocalityVersion != nil {
		locality = &Locality{Version: 1}
	}
	var activity *Activity
	if v := streams[rootPID][0].ActivityVersion; v != nil {
		activity = &Activity{Version: *v}
	}
	var repLocality *REPLocality
	if streams[rootPID][0].REPLocalityVersion != nil {
		repLocality = &REPLocality{Version: 1}
	}
	images := 0
	repKnown, repEnabled, breakdownEnabled := false, false, false
	sum := func(row event, isExec bool) error {
		counts, err := terminalCounters(row, isExec, repEnabled)
		if err != nil {
			return err
		}
		breakdown, err := terminalREPBreakdown(row, repEnabled, breakdownEnabled)
		if err != nil {
			return err
		}
		if breakdown != nil {
			breakdownTotals, err = breakdownTotals.checkedAdd(*breakdown)
			if err != nil {
				return err
			}
		}
		if (row.LatencyBoundX16 != nil) != (latency != nil) {
			return errors.New("latency bound capability mismatch")
		}
		if latency != nil {
			work := *row.LatencyBoundX16
			if row.Instructions > work/4 {
				return errors.New("latency bound below issue cost")
			}
			if work > math.MaxUint64-latency.CyclesX16 {
				return errors.New("latency bound aggregate overflow")
			}
			latency.CyclesX16 += work
		}
		if (row.MemoryOperandBytes != nil) != (operandBytes != nil) {
			return errors.New("memory operand bytes capability mismatch")
		}
		if operandBytes != nil {
			if row.Signals != 0 {
				return errors.New("memory operand bytes interrupted by signal")
			}
			if *row.MemoryOperandBytes > math.MaxUint64-operandBytes.Bytes {
				return errors.New("memory operand bytes aggregate overflow")
			}
			operandBytes.Bytes += *row.MemoryOperandBytes
		}
		if err := locality.addTerminal(row); err != nil {
			return err
		}
		if err := activity.addTerminal(&row); err != nil {
			return err
		}
		if err := repLocality.addTerminal(&row, breakdown); err != nil {
			return err
		}
		for i, value := range counts {
			if totals[i] > math.MaxUint64-value {
				return errors.New("tree counter overflow")
			}
			totals[i] += value
		}
		images++
		return nil
	}
	for pid, rows := range streams {
		if !validPID(pid) || len(rows) == 0 || len(rows) > maxEvents {
			return Report{}, errors.New("invalid process stream")
		}
		live := ""
		ended := false
		sequence := uint64(0)
		var pending *event
		for i := range rows {
			row := rows[i]
			if row.Schema != 1 || row.ClientVersion != 1 || row.Metric != Metric || row.Authority != Authority || row.PID != pid {
				return Report{}, errors.New("record version or identity mismatch")
			}
			if row.REPBreakdownVersion != nil && *row.REPBreakdownVersion != 1 {
				return Report{}, errors.New("unsupported REP breakdown version")
			}
			prefix := strconv.Itoa(pid) + "-"
			if !strings.HasPrefix(row.Segment, prefix) || !segmentSuffix.MatchString(strings.TrimPrefix(row.Segment, prefix)) {
				return Report{}, errors.New("invalid image segment")
			}
			if row.Event == "start" {
				if ended || segments[row.Segment] || row.Seq != 1 || row.SDKVersion != "11.3.0" {
					return Report{}, errors.New("invalid start or reused PID")
				}
				if repKnown && repEnabled != row.REPEnabled {
					return Report{}, errors.New("mixed REP modes")
				}
				if repKnown && breakdownEnabled != (row.REPBreakdownVersion != nil) {
					return Report{}, errors.New("mixed REP breakdown capabilities")
				}
				if (row.LatencyBoundVersion != nil) != (latency != nil) {
					return Report{}, errors.New("mixed latency bound capabilities")
				}
				if (row.MemoryOperandBytesVersion != nil) != (operandBytes != nil) {
					return Report{}, errors.New("mixed memory operand bytes capabilities")
				}
				if (row.MeterProtectionVersion != nil) != (protection != nil) {
					return Report{}, errors.New("mixed meter protection capabilities")
				}
				if (row.LocalityVersion != nil) != (locality != nil) {
					return Report{}, errors.New("mixed locality capabilities")
				}
				if (row.ActivityVersion != nil) != (activity != nil) ||
					activity != nil && *row.ActivityVersion != activity.Version {
					return Report{}, errors.New("mixed activity capabilities")
				}
				if (row.REPLocalityVersion != nil) != (repLocality != nil) {
					return Report{}, errors.New("mixed REP locality capabilities")
				}
				repKnown = true
				repEnabled = row.REPEnabled
				breakdownEnabled = row.REPBreakdownVersion != nil
				if live == "" {
					if pid == rootPID {
						if row.Origin != "initial" || row.ParentPID != 0 || row.ParentSegment != "" {
							return Report{}, errors.New("invalid root origin")
						}
					} else if row.Origin != "fork" || !validPID(row.ParentPID) {
						return Report{}, errors.New("unlinked child origin")
					}
					processes[pid] = lineage{int(row.ParentPID), row.ParentSegment}
				} else {
					if pending == nil || row.Origin != "initial" || row.ParentPID != 0 || row.ParentSegment != "" {
						return Report{}, errors.New("exec image without checkpoint")
					}
					if err := sum(*pending, true); err != nil {
						return Report{}, err
					}
				}
				live = row.Segment
				segments[live] = true
				sequence = 1
				pending = nil
				continue
			}
			sequence++
			if live == "" || ended || row.Segment != live || row.Seq != sequence {
				return Report{}, errors.New("event outside live image or sequence gap")
			}
			switch row.Event {
			case "cpu_feature_violation":
				if row.CPUFeature == nil || (*row.CPUFeature != "avx" && *row.CPUFeature != "simd") ||
					(policy != *row.CPUFeature && policy != "avx,simd") {
					return Report{}, errors.New("CPU violation outside requested policy")
				}
				return Report{}, errors.New("disallowed CPU feature: " + *row.CPUFeature)
			case "spawn":
				if !validPID(row.ChildPID) || row.ChildPID == uint64(pid) || !row.Supported {
					return Report{}, errors.New("invalid child edge")
				}
				child := int(row.ChildPID)
				if _, exists := edges[child]; exists {
					return Report{}, errors.New("duplicate child edge")
				}
				if row.Syscall != 56 && row.Syscall != 57 && row.Syscall != 58 && row.Syscall != 435 {
					return Report{}, errors.New("invalid spawn syscall")
				}
				edges[child] = lineage{pid, live}
			case "exec_attempt":
				if pending != nil {
					return Report{}, errors.New("missing exec result")
				}
				copy := row
				pending = &copy
			case "exec_failed":
				if pending == nil || row.Result >= 0 || (row.Syscall != 59 && row.Syscall != 322) {
					return Report{}, errors.New("invalid failed exec")
				}
				pending = nil
			case "end":
				if pending != nil {
					return Report{}, errors.New("exec outcome missing")
				}
				if err := sum(row, false); err != nil {
					return Report{}, err
				}
				ended = true
			default:
				return Report{}, errors.New("unsupported lifecycle event")
			}
		}
		if !ended {
			return Report{}, errors.New("process has no completed final image")
		}
	}
	if len(edges) != len(processes)-1 {
		return Report{}, errors.New("missing or unannounced child process")
	}
	for child, parent := range edges {
		actual, ok := processes[child]
		if !ok || actual != parent {
			return Report{}, errors.New("child lineage mismatch")
		}
		if _, ok := processes[parent.parent]; !ok {
			return Report{}, errors.New("child parent missing")
		}
	}
	visited := map[int]bool{rootPID: true}
	for range processes {
		for child, parent := range edges {
			if visited[parent.parent] {
				visited[child] = true
			}
		}
	}
	if len(visited) != len(processes) {
		return Report{}, errors.New("disconnected process graph")
	}
	quality := "uninterrupted"
	if totals[4] != 0 {
		quality = "signals_observed"
	}
	var breakdown *REPBreakdown
	if breakdownEnabled {
		breakdown = &breakdownTotals
	}
	if activity != nil && (locality == nil || !activity.validFor(locality.SerialFar)) {
		return Report{}, errors.New("invalid aggregate activity counts")
	}
	if repLocality != nil && !repLocality.validFor(breakdown) {
		return Report{}, errors.New("invalid aggregate REP locality counts")
	}
	return Report{Schema: 1, ClientVersion: 1, Metric: Metric, Authority: Authority, Scope: Scope, REPEnabled: repEnabled, Complete: true, Quality: quality, Instructions: &totals[0], REPBytes: &totals[1], REPEntries: &totals[2], UnsupportedREPEntries: &totals[3], SignalsObserved: totals[4], Processes: len(processes), Images: images,
		IntegrityVerified: diagnosticFalse(), MeasurementContract: DiagnosticContract(), REPTelemetryStatus: repTelemetryStatus(repEnabled, totals[3]),
		REPBreakdown: breakdown, LatencyBound: latency, MemoryOperandBytes: operandBytes, MeterProtection: protection,
		Locality: locality, Activity: activity, REPLocality: repLocality, DisallowedCPUFeatures: features, CPUIDProfile: cpuid}, nil
}

func CollectDirectory(directory string, rootPID int) Report {
	streams, err := readStreams(directory)
	if err != nil {
		return incomplete(err.Error())
	}
	report, err := aggregate(streams, rootPID)
	if err != nil {
		result := incomplete(err.Error())
		result.nativeCPUFeatures = report.nativeCPUFeatures
		return result
	}
	return report
}
