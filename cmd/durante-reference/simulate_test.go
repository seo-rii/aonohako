package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/iotest"
)

func simulationReports(t *testing.T) (cpp, rust []byte) {
	t.Helper()
	raw, err := os.ReadFile("../../internal/durante/testdata/device_v15.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases map[string]json.RawMessage
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	return cases["median/192000/1/0/two_multisets"], cases["jumps/90000/0/1/deque"]
}

func TestSimulateReportAndStream(t *testing.T) {
	cpp, rust := simulationReports(t)
	var stdout, stderr bytes.Buffer
	path := filepath.Join(t.TempDir(), "report.json")
	if err := os.WriteFile(path, cpp, 0600); err != nil {
		t.Fatal(err)
	}
	if code := run(context.Background(), []string{"simulate", "-report", path}, &stdout, &stderr); code != 0 {
		t.Fatalf("code=%d stderr=%s", code, &stderr)
	}
	var single map[string]json.RawMessage
	if err := json.Unmarshal(stdout.Bytes(), &single); err != nil {
		t.Fatal(err)
	}
	if string(single["authority"]) != `"diagnostic_only"` || string(single["trusted_verdict_eligible"]) != "false" ||
		single["model_sha256"] == nil || single["estimated_cpu_ns"] == nil ||
		single["limit_ms"] != nil || single["simulated_over_limit"] != nil {
		t.Fatalf("unexpected diagnostic: %s", &stdout)
	}
	checkProjection := func(raw json.RawMessage, ns, ms, over string) {
		t.Helper()
		var p map[string]json.RawMessage
		if err := json.Unmarshal(raw, &p); err != nil {
			t.Fatal(err)
		}
		if string(p["estimated_cpu_ns"]) != ns || string(p["estimated_cpu_ms_ceil"]) != ms ||
			string(p["simulated_over_limit"]) != over {
			t.Fatalf("unexpected worker projection: %s", raw)
		}
	}
	checkProjection(single["worker_projection"], "60733450", "61", "")

	// Use the exact rounded-up limit. Exercise a full-size CRLF line and a final line without LF.
	var input bytes.Buffer
	if err := json.Compact(&input, cpp); err != nil {
		t.Fatal(err)
	}
	input.WriteString(strings.Repeat(" ", maxSimulationReport-input.Len()) + "\r\n")
	if err := json.Compact(&input, rust); err != nil {
		t.Fatal(err)
	}
	limit := string(single["estimated_cpu_ms_ceil"])
	stdout.Reset()
	if code := simulate([]string{"-jsonl", "-report", "-", "-limit-ms", limit}, &input, &stdout, &stderr); code != 0 {
		t.Fatalf("code=%d stderr=%s", code, &stderr)
	}
	lines := strings.Split(strings.TrimSuffix(stdout.String(), "\n"), "\n")
	if len(lines) != 2 {
		t.Fatalf("got %d lines", len(lines))
	}
	for i, line := range lines {
		var record map[string]json.RawMessage
		if err := json.Unmarshal([]byte(line), &record); err != nil {
			t.Fatal(err)
		}
		if string(record["limit_ms"]) != limit || !bytes.Equal(record["model_sha256"], single["model_sha256"]) ||
			record["estimated_cpu_ns"] == nil || bytes.Equal(record["estimated_cpu_ns"], single["estimated_cpu_ns"]) != (i == 0) ||
			(i == 0 && string(record["simulated_over_limit"]) != "false") {
			t.Fatalf("unexpected estimate at line %d: %s", i+1, line)
		}
		if i == 0 {
			// The raw prediction fits exactly at 51 ms, the projection exceeds it.
			checkProjection(record["worker_projection"], "60733450", "61", "true")
		} else {
			checkProjection(record["worker_projection"], "6087497", "7", "false")
		}
	}
}

func TestSimulateErrors(t *testing.T) {
	cpp, _ := simulationReports(t)
	var valid bytes.Buffer
	if err := json.Compact(&valid, cpp); err != nil {
		t.Fatal(err)
	}
	row := valid.String()
	oversize := row + strings.Repeat(" ", maxSimulationReport-len(row)+1)
	for _, tc := range []struct {
		args  []string
		input string
	}{
		{nil, ""},
		{nil, row + "\n" + row},
		{nil, "{\"work_measurement\":" + row + "}"},
		{nil, `{"worker_projection":{},` + row[1:]},
		{nil, oversize},
		{[]string{"-jsonl"}, ""},
		{[]string{"-report", filepath.Join(t.TempDir(), "missing")}, row},
		{[]string{"-limit-ms", "0"}, row},
		{[]string{"-limit-ms", "-1"}, row},
		{[]string{"-limit-ms", "18446744073709551616"}, row},
		{[]string{"extra"}, row},
	} {
		var stdout, stderr bytes.Buffer
		code := simulate(tc.args, strings.NewReader(tc.input), &stdout, &stderr)
		if code == 0 || stdout.Len() != 0 || stderr.Len() == 0 {
			t.Fatalf("args=%v bytes=%d code=%d stderr=%s", tc.args, len(tc.input), code, &stderr)
		}
	}
	for _, bad := range []string{"", "{", "null", oversize, oversize + "  "} {
		var stdout, stderr bytes.Buffer
		input := strings.NewReader(row + "\n" + bad + "\n" + row)
		if code := simulate([]string{"-jsonl"}, input, &stdout, &stderr); code == 0 ||
			!strings.Contains(stderr.String(), "line 2") || strings.Count(stdout.String(), "\n") != 1 {
			t.Fatalf("bad line length=%d code=%d stderr=%s", len(bad), code, &stderr)
		}
	}
}

func TestSimulationIOErrors(t *testing.T) {
	cpp, _ := simulationReports(t)
	var valid bytes.Buffer
	if err := json.Compact(&valid, cpp); err != nil {
		t.Fatal(err)
	}
	r, w := io.Pipe()
	r.Close()
	defer w.Close()
	for _, args := range [][]string{nil, {"-jsonl"}} {
		if simulate(args, iotest.ErrReader(io.ErrUnexpectedEOF), io.Discard, io.Discard) == 0 {
			t.Fatal("read failure accepted")
		}
		if simulate(args, bytes.NewReader(valid.Bytes()), w, io.Discard) == 0 {
			t.Fatal("write failure accepted")
		}
	}
}
