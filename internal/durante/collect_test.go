package durante

import (
	"bytes"
	"encoding/json"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func start(pid int, segment string, origin string, parent int, parentSegment string) event {
	return event{Schema: 1, ClientVersion: 1, Metric: Metric, Authority: Authority, PID: pid, Segment: segment, Seq: 1, Event: "start", SDKVersion: "11.3.0", Origin: origin, ParentPID: uint64(parent), ParentSegment: parentSegment, REPEnabled: true}
}
func next(base event, seq uint64, kind string) event { base.Seq = seq; base.Event = kind; return base }
func end(base event, seq, count uint64) event {
	r := next(base, seq, "end")
	r.Instructions = count
	r.Valid = true
	r.ThreadsComplete = true
	r.ThreadsStarted = 1
	r.ThreadsFinished = 1
	r.ExitSeen = true
	r.Quality = "uninterrupted"
	return r
}
func basicTree() map[int][]event {
	p := start(10, "10-1", "initial", 0, "")
	c := start(20, "20-1", "fork", 10, p.Segment)
	spawn := next(p, 2, "spawn")
	spawn.ChildPID = 20
	spawn.Syscall = 57
	spawn.Supported = true
	return map[int][]event{10: {p, spawn, end(p, 3, 100)}, 20: {c, end(c, 2, 200)}}
}
func TestAggregateForkAndExecWithoutDoubleCounting(t *testing.T) {
	rows := basicTree()
	c := rows[20][0]
	checkpoint := end(c, 2, 200)
	checkpoint.Event = "exec_attempt"
	checkpoint.ExitSeen = false
	childImage := start(20, "20-2", "initial", 0, "")
	rows[20] = []event{c, checkpoint, childImage, end(childImage, 2, 300)}
	r, err := aggregate(rows, 10)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Complete || *r.Instructions != 600 || r.Processes != 2 || r.Images != 3 {
		t.Fatalf("unexpected aggregate: %+v", r)
	}
}
func TestFailedExecUsesFinalCumulativeCountOnly(t *testing.T) {
	p := start(10, "10-1", "initial", 0, "")
	checkpoint := end(p, 2, 100)
	checkpoint.Event = "exec_attempt"
	fail := next(p, 3, "exec_failed")
	fail.Syscall = 59
	fail.Result = -2
	r, err := aggregate(map[int][]event{10: {p, checkpoint, fail, end(p, 4, 150)}}, 10)
	if err != nil || *r.Instructions != 150 || r.Images != 1 {
		t.Fatalf("count=%+v err=%v", r, err)
	}
}
func TestExecAttemptRequiresTotalsOnlyWhenSelected(t *testing.T) {
	started := start(10, "10-1", "initial", 0, "")
	attempt := end(started, 2, 100)
	attempt.Event, attempt.ExitSeen = "exec_attempt", false
	failed := next(started, 3, "exec_failed")
	failed.Syscall, failed.Result = 59, -2
	replaced := start(10, "10-2", "initial", 0, "")
	raw, err := json.Marshal(attempt)
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{
		"instructions", "rep_bytes", "rep_entries", "unsupported_rep_entries", "signals_observed",
		"valid", "accounting_error", "threads_started", "threads_finished", "threads_complete",
		"quality", "app_exit_code",
	} {
		t.Run(key, func(t *testing.T) {
			var fields map[string]json.RawMessage
			if err := json.Unmarshal(raw, &fields); err != nil {
				t.Fatal(err)
			}
			decode := func() (event, error) {
				data, err := json.Marshal(fields)
				if err != nil {
					t.Fatal(err)
				}
				return decodeEvent(data)
			}
			delete(fields, key)
			provisional, err := decode()
			if err != nil {
				t.Fatal(err)
			}
			r, err := aggregate(map[int][]event{10: {started, provisional, failed, end(started, 4, 125)}}, 10)
			if err != nil || !r.Complete || r.Images != 1 || *r.Instructions != 125 {
				t.Fatalf("failed exec: %+v, %v", r, err)
			}
			if _, err := aggregate(map[int][]event{10: {started, provisional, replaced, end(replaced, 2, 25)}}, 10); err == nil {
				t.Fatal("successful exec accepted a missing terminal field")
			}
			fields[key] = json.RawMessage("null")
			if _, err := decode(); err == nil {
				t.Fatal("provisional counter with the wrong type")
			}
			delete(fields, key)
			delete(fields, "seq")
			if _, err := decode(); err == nil {
				t.Fatal("missing event header")
			}
		})
	}
}

func TestNonzeroExitAndSignalsAreExplicitlyQualified(t *testing.T) {
	p := start(10, "10-1", "initial", 0, "")
	e := end(p, 2, 100)
	e.ExitCode = 7
	e.Signals = 1
	e.Quality = "signals_observed"
	r, err := aggregate(map[int][]event{10: {p, e}}, 10)
	if err != nil || !r.Complete || r.Quality != "signals_observed" || r.SignalsObserved != 1 {
		t.Fatalf("report=%+v err=%v", r, err)
	}
}
func TestAggregateRejectsIncompleteAndInconsistentTree(t *testing.T) {
	tests := map[string]func(map[int][]event){
		"missing child":           func(m map[int][]event) { delete(m, 20) },
		"unannounced child":       func(m map[int][]event) { m[10] = []event{m[10][0], end(m[10][0], 2, 100)} },
		"lineage mismatch":        func(m map[int][]event) { m[20][0].ParentSegment = "10-9" },
		"killed child":            func(m map[int][]event) { m[20] = m[20][:1] },
		"duplicate sequence":      func(m map[int][]event) { m[20][1].Seq = 1 },
		"missing thread":          func(m map[int][]event) { m[20][1].ThreadsFinished = 0 },
		"counter overflow":        func(m map[int][]event) { m[20][1].Instructions = math.MaxUint64 },
		"unsupported spawn":       func(m map[int][]event) { m[10][1].Supported = false },
		"signal quality mismatch": func(m map[int][]event) { m[20][1].Signals = 1 },
		"mixed rep":               func(m map[int][]event) { m[20][0].REPEnabled = false },
		"fake authority":          func(m map[int][]event) { m[20][0].Authority = "authoritative" },
		"reused PID":              func(m map[int][]event) { m[20] = append(m[20], m[20][0]) },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			m := basicTree()
			mutate(m)
			if _, err := aggregate(m, 10); err == nil {
				t.Fatal("invalid tree accepted")
			}
		})
	}
}
func writeTree(t testing.TB, dir string) {
	t.Helper()
	for pid, rows := range basicTree() {
		var b strings.Builder
		for _, r := range rows {
			raw, err := json.Marshal(r)
			if err != nil {
				t.Fatal(err)
			}
			b.Write(raw)
			b.WriteByte('\n')
		}
		name := "process-10.jsonl"
		if pid == 20 {
			name = "process-20.jsonl"
		}
		if err := os.WriteFile(filepath.Join(dir, name), []byte(b.String()), 0600); err != nil {
			t.Fatal(err)
		}
	}
}
func TestCollectorReadsCompleteTree(t *testing.T) {
	dir := t.TempDir()
	writeTree(t, dir)
	r := CollectDirectory(dir, 10)
	if !r.Complete || r.Instructions == nil || *r.Instructions != 300 {
		t.Fatalf("%+v", r)
	}
}

// The ordinary worker must agree with the Durante CLI even when a field
// is optional on this event or unknown to all three collectors.
func TestCollectorExtensionNumberRange(t *testing.T) {
	// JSON numbers in extensions must round to finite binary64 even if the
	// significand exceeds the decimal buffer used by strconv.ParseFloat.
	line, err := json.Marshal(start(10, "10-1", "initial", 0, ""))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		number string
		finite bool
	}{
		{"1" + strings.Repeat("0", 800) + "e-491", false},
		{"-1" + strings.Repeat("0", 800) + ".0E-492", true},
		{"1" + strings.Repeat("0", 1300) + "e-1000", true},
		{"17976931348623158" + strings.Repeat("0", 1000) + "e-708", true},
		{"17976931348623159" + strings.Repeat("0", 1000) + "e-708", false},
		{"1" + strings.Repeat("0", 1000) + "e-99999999999999999999", true},
	} {
		raw := string(line[:len(line)-1]) + `,"extra":` + tc.number + "}"
		if _, err := decodeEvent([]byte(raw)); (err == nil) != tc.finite {
			t.Errorf("number ending %q, want finite=%v, err %v", tc.number[len(tc.number)-10:], tc.finite, err)
		}
	}
}

func TestCollectorScalarBoundaries(t *testing.T) {
	// Include punctuation from the enclosing object, odd and even runs of
	// backslashes, escaped Unicode, and numeric spellings near wire limits.
	for _, raw := range []string{
		`""`, `"key:s, [}, true"`, `"a\",\"b"`, `"문자\\"`, `"\\\\\"x\t\u0022"`,
		`"\uD83D\uDE01,\u0061"`, `"\r\n\u0000"`, "true", "false", "null",
		"0", "-0", "1.20e-05", "-9223372036854775808", "18446744073709551615",
	} {
		d := json.NewDecoder(strings.NewReader(raw))
		d.UseNumber()
		want, err := d.Token()
		if err != nil || !ValidJSONText([]byte(raw)) {
			t.Fatalf("bad fixture %q: %v", raw, err)
		}
		for _, tail := range []string{"", " \t", ` , "next":42`} {
			got, rest, err := eventScalar([]byte("\t " + raw + tail))
			if err != nil || string(got) != raw || string(rest) != strings.TrimSpace(tail) {
				t.Errorf("scalar %q: got %q, rest %q, err %v", raw, got, rest, err)
			}
			if s, ok := eventString(got); ok != (raw[0] == '"') || (ok && string(s) != want) {
				t.Errorf("eventString(%q) got %q, %v, want token %v", raw, s, ok, want)
			}
		}
	}
}

// Cross-check the slice scanner against encoding/json on complete scalars.
// Everything after the scalar must be available for the next field.
func FuzzCollectorScalar(f *testing.F) {
	for _, seed := range []string{`"\uD83D\uDE01"`, `"comma,colon:quote\""`, `"문자\\"`,
		"true", "false", "null", "-0", "1e-999", "1e309", "18446744073709551615", "{}", "[0]"} {
		f.Add([]byte(seed))
	}
	f.Fuzz(func(t *testing.T, raw []byte) {
		if len(raw) > maxLineBytes || !ValidJSONText(raw) {
			return
		}
		trimmed := bytes.TrimSpace(raw)
		decoder := json.NewDecoder(bytes.NewReader(raw))
		decoder.UseNumber()
		token, err := decoder.Token()
		if err != nil {
			t.Fatal(err)
		}
		const suffix = `, "following":123`
		data := append(bytes.Clone(raw), suffix...)
		value, rest, err := eventScalar(data)
		if _, nested := token.(json.Delim); nested {
			if err == nil {
				t.Fatal("accepted nested event field")
			}
			return
		}
		if err != nil || !bytes.Equal(value, trimmed) || string(rest) != suffix {
			t.Fatalf("scalar %q split into %q, %q (%v)", raw, value, rest, err)
		}
		s, quoted := eventString(value)
		want, isString := token.(string)
		if quoted != isString || (quoted && string(s) != want) {
			t.Fatalf("scalar %q decoded to %q, want %v", raw, s, token)
		}
	})
}

func TestCollectorEscapedFieldsAndWhitespace(t *testing.T) {
	row := end(start(10, "10-1", "initial", 0, ""), 2, math.MaxUint64)
	row.ParentSegment = "escaped\",\t{\\\" : }"
	raw, err := json.Marshal(row)
	if err != nil {
		t.Fatal(err)
	}
	body := strings.Replace(string(raw), `"instructions":`, "\t\"instr\\u0075ctions\" \t: ", 1)
	body = strings.TrimSuffix(body, "}") + ` , "a,b" : " :,} ", "a:b":true, "c":-1e-30  }`
	if got, err := decodeEvent([]byte("  " + body + "\t")); err != nil || !reflect.DeepEqual(got, row) {
		t.Fatalf("escaped key or scalar changed event: %+v, %v", got, err)
	}
	for _, extra := range []string{`"instructions":9`, `"a\u002cb":false`, `"nest":{}`, `"nest":[{}]`, `"bad":"\`} {
		if _, err := decodeEvent([]byte(strings.TrimSuffix(body, "}") + "," + extra + "}")); err == nil {
			t.Errorf("accepted malformed or duplicate field %q", extra)
		}
	}
}

func TestCollectorStrictEventScalars(t *testing.T) {
	base, err := json.Marshal(end(start(10, "10-1", "initial", 0, ""), 2, 42))
	if err != nil {
		t.Fatal(err)
	}
	line := func(extra string) []byte {
		return []byte(strings.TrimSuffix(string(base), "}") + "," + extra + "}")
	}
	for _, extra := range []string{
		`"extra":1e309`, `"extra":-1e309`, `"extra":` + strings.Repeat("9", 500),
		`"extra":"\ud800"`, `"\uDC00":1`, `"extra":"\ud800\u0010"`,
		`"extra":"\uDFFF\uD800"`, `"extra":true,"\u0065xtra":false`,
	} {
		if _, err := decodeEvent(line(extra)); err == nil {
			t.Errorf("accepted malformed extension %.60q", extra)
		}
	}
	for _, extra := range []string{
		`"extra":null`, `"extra":1.7976931348623157e308`, `"extra":1e-999`,
		`"extra":"\\ud800"`, `"extra":"\uD800\udc00"`, `"\uFFFD":"\r"`,
		`"REP_BYTES":10,"APP_EXIT_CODE":1,"VALID":false`,
	} {
		got, err := decodeEvent(line(extra))
		if err != nil || got.REPBytes != 0 || got.ExitCode != 0 || !got.Valid || got.Instructions != 42 {
			t.Errorf("extension %q changed the event, err=%v", extra, err)
		}
	}
	// An actual start omits end, exec and spawn fields. If present they
	// must still have the types required by the wire contract.
	startLine := `{"schema":1,"client_version":1,"event":"start","metric":"bb_entry_app_instructions","authority":"diagnostic_only","pid":1,"segment":"1-1","seq":1,"sdk_version":"11.3.0","origin":"initial","parent_pid":0,"parent_segment":"","rep_bytes_enabled":true}`
	for _, extra := range []string{
		`"supported":null`, `"result":null`, `"result":-0`, `"rep_bytes":null`, `"signals_observed":null`,
		`"quality":null`, `"child_pid":-1`, `"valid":null`, `"threads_complete":null`, `"syscall":-0`,
	} {
		if _, err := decodeEvent([]byte(strings.TrimSuffix(startLine, "}") + "," + extra + "}")); err == nil {
			t.Errorf("accepted mistyped field %s", extra)
		}
	}
}

// A lifecycle number on an event that ignores it still has the full
// unsigned wire range. Never narrow an active PID or syscall before
// checking the permitted values.
func TestCollectorValidatesLifecycleNumbersBeforeNarrowing(t *testing.T) {
	for _, n := range []uint64{math.MaxInt64 + 1, math.MaxUint64} {
		row := end(start(10, "10-1", "initial", 0, ""), 2, 123)
		row.ParentPID, row.ChildPID, row.Syscall = n, n, n
		raw, err := json.Marshal(row)
		if err != nil {
			t.Fatal(err)
		}
		if got, err := decodeEvent(raw); err != nil || got.ParentPID != n || got.ChildPID != n || got.Syscall != n {
			t.Fatalf("unused lifecycle value %d failed to round trip: %v", n, err)
		}
	}
	for _, field := range []string{"parent_pid", "child_pid", "syscall"} {
		rows := basicTree()
		switch field {
		case "parent_pid":
			rows[20][0].ParentPID = 1<<32 | 10
		case "child_pid":
			rows[10][1].ChildPID = 1<<32 | 20
		case "syscall":
			rows[10][1].Syscall = 1<<32 | 57
		}
		if _, err := aggregate(rows, 10); err == nil {
			t.Errorf("accepted wrapped %s", field)
		}
	}
}

func TestCollectorOptionalCounterStorage(t *testing.T) {
	// Exercise every optional ordinary v15 terminal counter, including
	// explicit zero. Changing one field must never change another row
	// or another field in this row, even if the values match.
	want := withActivityV2(repLocalityTree())[10][2]
	want.ActivityLoadDelayX4 = repCount(math.MaxUint64)
	seen := make(map[*uint64]bool)
	for pass, hops := range []*uint64{repCount(0), nil} {
		want.ActivityBoundedHops = hops
		raw, err := json.Marshal(want)
		if err != nil {
			t.Fatal(err)
		}
		got, err := decodeEvent(raw)
		if err != nil || !reflect.DeepEqual(got, want) {
			t.Fatalf("pass %d: changed counter or presence: %+v, %v", pass, got, err)
		}
		v := reflect.ValueOf(got)
		for i := 0; i < v.NumField(); i++ {
			value, ok := v.Field(i).Interface().(*uint64)
			if ok && value != nil {
				if seen[value] {
					t.Fatalf("pass %d: counter %s shares storage", pass, v.Type().Field(i).Name)
				}
				seen[value] = true
			}
		}
	}
	raw, err := json.Marshal(want)
	if err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []string{"18446744073709551616", "-1", "1.0", "null", `"0"`} {
		line := strings.Replace(string(raw), "18446744073709551615", invalid, 1)
		if _, err := decodeEvent([]byte(line)); err == nil {
			t.Errorf("accepted invalid optional counter %s", invalid)
		}
	}
}

func BenchmarkDecodeActivityEvent(b *testing.B) {
	r := end(start(10, "10-1", "initial", 0, ""), 2, 851979)
	one := uint64(1)
	r.LocalitySerialPairs, r.LocalitySerialFar = &one, &one
	r.LocalityParallelPairs, r.LocalityParallelFar = &one, &one
	r.ActivityBlocks, r.ActivityBranchPairs, r.ActivityChanges = &one, &one, &one
	r.ActivityDivides, r.ActivityIndirect, r.ActivityExcessX4 = &one, &one, &one
	r.ActivityAddresses, r.ActivityRegions, r.ActivityPressureX128 = &one, &one, &one
	benchmarkDecodeEvent(b, r)
}

func BenchmarkDecodeV15Event(b *testing.B) {
	benchmarkDecodeEvent(b, withActivityV2(repLocalityTree())[10][2])
}

func benchmarkDecodeEvent(b *testing.B, r event) {
	line, err := json.Marshal(r)
	if err != nil {
		b.Fatal(err)
	}
	b.ReportAllocs()
	b.SetBytes(int64(len(line)))
	for b.Loop() {
		if _, err := decodeEvent(line); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkCollectDirectory(b *testing.B) {
	dir := b.TempDir()
	writeTree(b, dir)
	b.ReportAllocs()
	for b.Loop() {
		r := CollectDirectory(dir, 10)
		if !r.Complete || r.Instructions == nil || *r.Instructions != 300 {
			b.Fatalf("unexpected aggregate: %+v", r)
		}
	}
}

func TestCollectorRejectsUnsafeOrMalformedFiles(t *testing.T) {
	for _, kind := range []string{"symlink", "hardlink", "truncated", "CRLF", "internal CR", "duplicate key", "nested duplicate key", "invalid UTF-8", "null field", "extra entry", "oversized", "directory"} {
		t.Run(kind, func(t *testing.T) {
			dir := t.TempDir()
			writeTree(t, dir)
			p := filepath.Join(dir, "process-20.jsonl")
			switch kind {
			case "symlink":
				os.Remove(p)
				os.Symlink("/etc/passwd", p)
			case "hardlink":
				os.Remove(p)
				os.Link(filepath.Join(dir, "process-10.jsonl"), p)
			case "directory":
				os.Remove(p)
				os.Mkdir(p, 0700)
			case "truncated":
				data, _ := os.ReadFile(p)
				os.WriteFile(p, data[:len(data)-1], 0600)
			case "CRLF", "internal CR":
				data, err := os.ReadFile(p)
				if err != nil {
					t.Fatal(err)
				}
				sep := "\n"
				if kind == "internal CR" {
					sep = ","
				}
				if err := os.WriteFile(p, []byte(strings.Replace(string(data), sep, "\r"+sep, 1)), 0600); err != nil {
					t.Fatal(err)
				}
			case "duplicate key":
				data, _ := os.ReadFile(p)
				data = []byte(strings.Replace(string(data), `"schema":1`, `"schema":1,"schema":1`, 1))
				os.WriteFile(p, data, 0600)
			case "nested duplicate key":
				data, _ := os.ReadFile(p)
				data = []byte(strings.Replace(string(data), `"schema":1`, `"extension":{"key":1,"key":2},"schema":1`, 1))
				os.WriteFile(p, data, 0600)
			case "invalid UTF-8":
				data, _ := os.ReadFile(p)
				data = []byte(strings.Replace(string(data), `"schema":1`, "\"extension\":\"\xff\",\"schema\":1", 1))
				os.WriteFile(p, data, 0600)
			case "null field":
				data, _ := os.ReadFile(p)
				data = []byte(strings.Replace(string(data), `"parent_pid":10`, `"parent_pid":null`, 1))
				os.WriteFile(p, data, 0600)
			case "extra entry":
				os.WriteFile(filepath.Join(dir, "secret"), []byte("x"), 0600)
			case "oversized":
				os.WriteFile(p, []byte(strings.Repeat("x", maxFileBytes+1)), 0600)
			}
			r := CollectDirectory(dir, 10)
			if r.Complete || r.Instructions != nil || r.Reason == "" {
				t.Fatalf("unsafe report accepted: %+v", r)
			}
		})
	}
}

func protocolVendorVersion() string {
	return map[string]string{
		engineProfileV11:   "v11",
		engineProfileV12:   "v12",
		engineProfileV13:   "v13",
		engineProfileV14:   "v14",
		engineProfileV14R1: "v14r1",
		engineProfileV15:   "v15",
		engineProfileV15R1: "v15r1",
	}[EngineProfile]
}

// Shared vectors are pinned with the client source so the Go and reference
// collectors must agree on lifecycle closure, child sums and strict field types.
func TestCollectorMatchesPinnedProtocolVectors(t *testing.T) {
	vectorsPath := "../../third_party/durante/tests/protocol_vectors.json"
	if supportsMemoryOperandBytes(EngineProfile) {
		version := protocolVendorVersion()
		source := filepath.Join(t.TempDir(), "upstream")
		cmd := exec.Command("python3", "../../scripts/verify_durante_vendor.py", "--version", version, "--output", source)
		if output, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("materialize %s protocol vectors: %v: %s", version, err, output)
		}
		vectorsPath = filepath.Join(source, "tests", "protocol_vectors.json")
	}
	data, err := os.ReadFile(vectorsPath)
	if err != nil {
		t.Fatal(err)
	}
	var vectors struct {
		Schema int `json:"schema"`
		Cases  []struct {
			Name     string                       `json:"name"`
			RootPID  int                          `json:"root_pid"`
			Files    map[string][]json.RawMessage `json:"files"`
			Valid    bool                         `json:"valid"`
			Expected struct {
				Instructions       *uint64             `json:"instructions"`
				Processes          *int                `json:"process_count"`
				Images             *int                `json:"image_count"`
				Signals            *uint64             `json:"signals_observed"`
				Quality            string              `json:"quality"`
				REPBreakdown       *REPBreakdown       `json:"rep_breakdown"`
				LatencyBound       *LatencyBound       `json:"latency_bound"`
				MemoryOperandBytes *MemoryOperandBytes `json:"memory_operand_bytes"`
				Locality           *Locality           `json:"locality"`
				Activity           *Activity           `json:"activity"`
				REPLocality        *REPLocality        `json:"rep_locality"`
				REPTelemetryStatus string              `json:"rep_telemetry_status"`
				CPUIDProfile       string              `json:"cpuid_profile"`
			} `json:"expected"`
		} `json:"cases"`
	}
	if err := json.Unmarshal(data, &vectors); err != nil {
		t.Fatal(err)
	}
	if vectors.Schema != 1 || len(vectors.Cases) == 0 {
		t.Fatal("invalid protocol vectors")
	}
	for _, vector := range vectors.Cases {
		t.Run(vector.Name, func(t *testing.T) {
			dir := t.TempDir()
			for name, rows := range vector.Files {
				if filepath.Base(name) != name {
					t.Fatal("invalid fixture filename")
				}
				var stream strings.Builder
				for _, row := range rows {
					// Decode and re-encode RawMessage to remove pretty-print newlines.
					encoded, err := json.Marshal(row)
					if err != nil {
						t.Fatal(err)
					}
					stream.Write(encoded)
					stream.WriteByte('\n')
				}
				if err := os.WriteFile(filepath.Join(dir, name), []byte(stream.String()), 0600); err != nil {
					t.Fatal(err)
				}
			}
			r := CollectDirectory(dir, vector.RootPID)
			if r.Complete != vector.Valid {
				t.Fatalf("completeness mismatch: %+v", r)
			}
			if !vector.Valid {
				if r.Instructions != nil || r.REPBytes != nil || r.REPBreakdown != nil || r.LatencyBound != nil ||
					r.MemoryOperandBytes != nil || r.Locality != nil || r.Activity != nil || r.REPLocality != nil || r.Reason == "" {
					t.Fatalf("invalid report exposed totals: %+v", r)
				}
				return
			}
			e := vector.Expected
			// Upstream vectors specify the subset of aggregate fields relevant
			// to each case. Zero-valued expectations are still checked.
			if r.Instructions == nil || (e.Instructions != nil && *r.Instructions != *e.Instructions) ||
				(e.Processes != nil && r.Processes != *e.Processes) || (e.Images != nil && r.Images != *e.Images) ||
				(e.Signals != nil && r.SignalsObserved != *e.Signals) || (e.Quality != "" && r.Quality != e.Quality) {
				t.Fatalf("aggregate differs from reference: %+v", r)
			}
			if !reflect.DeepEqual(r.REPBreakdown, e.REPBreakdown) || !r.ValidREPTelemetry() || (e.REPTelemetryStatus != "" && r.REPTelemetryStatus != e.REPTelemetryStatus) {
				t.Fatalf("REP detail differs from reference: report=%+v breakdown=%+v want=%+v", r, r.REPBreakdown, e.REPBreakdown)
			}
			if r.CPUIDProfile != e.CPUIDProfile {
				t.Fatalf("CPUID profile receipt %q, want %q", r.CPUIDProfile, e.CPUIDProfile)
			}
			if !reflect.DeepEqual(r.MemoryOperandBytes, e.MemoryOperandBytes) {
				t.Fatalf("memory operand bytes = %+v, want %+v", r.MemoryOperandBytes, e.MemoryOperandBytes)
			}
			if !reflect.DeepEqual(r.Locality, e.Locality) {
				t.Fatalf("locality = %+v, want %+v", r.Locality, e.Locality)
			}
			if !reflect.DeepEqual(r.Activity, e.Activity) {
				t.Fatalf("activity = %+v, want %+v", r.Activity, e.Activity)
			}
			if !reflect.DeepEqual(r.REPLocality, e.REPLocality) {
				t.Fatalf("REP locality = %+v, want %+v", r.REPLocality, e.REPLocality)
			}
			if !reflect.DeepEqual(r.LatencyBound, e.LatencyBound) || !r.ValidLatencyBound() {
				t.Fatalf("latency bound = %+v, want %+v", r.LatencyBound, e.LatencyBound)
			}
		})
	}
}
