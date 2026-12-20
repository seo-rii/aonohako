package reference

import (
	"bytes"
	"encoding/json"
	"fmt"
	"maps"
	"math"
	"reflect"
	"strings"
	"testing"

	"aonohako/internal/durante"
)

func compactV15Sample(t testing.TB, sample []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	if err := json.Compact(&buf, sample); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}

func TestV15DecoderCompactStream(t *testing.T) {
	samples := v15Samples(t)
	a := string(compactV15Sample(t, samples["median/192000/1/0/two_multisets"]))
	b := string(compactV15Sample(t, samples["jumps/90000/0/1/deque"]))
	var d V15Decoder
	var scratch []byte
	compare := func(stream *V15Decoder, name string, text string, valid bool) {
		t.Helper()
		// A fresh stream always starts with the general decoder.
		want, wantErr := SimulateV15([]byte(text), 32)
		if (wantErr == nil) != valid {
			t.Fatalf("%s: unexpected manifest result: %v", name, wantErr)
		}
		// The command's scanner reuses its line buffer.
		scratch = append(scratch[:0], text...)
		got, err := stream.Simulate(scratch, 32)
		clear(scratch)
		if fmt.Sprint(err) != fmt.Sprint(wantErr) || !reflect.DeepEqual(got, want) {
			t.Fatalf("%s: compact %v, %v; manifest %v, %v", name, got, err, want, wantErr)
		}
	}
	check := func(name, text string, valid bool) {
		t.Helper()
		compare(&d, name, text, valid)
	}
	check("first", a, true)
	check("second", b, true)
	// Real responses follow Go struct order. Replays use sorted names.
	var report durante.Report
	if err := json.Unmarshal([]byte(a), &report); err != nil {
		t.Fatal(err)
	}
	wire, err := json.Marshal(report)
	if err != nil {
		t.Fatal(err)
	}
	previous := d
	check("worker", string(wire), true)
	check("worker repeat", string(wire), true)
	compare(&previous, "copied invalid", strings.Replace(a, `"blocks":56278`, `"blocks":0`, 1), false)
	compare(&previous, "copied recovered", b, true)
	check("original after copy", string(wire), true)
	if d.order[0] != "schema" || previous.order[0] != "activity" {
		t.Fatal("stream order changed in place")
	}
	check("worker duplicate", strings.Replace(string(wire), `"schema":1`, `"schema":1,"schema":1`, 1), false)
	check("archive", a, true)
	var fields map[string]json.RawMessage
	if err := json.Unmarshal([]byte(a), &fields); err != nil {
		t.Fatal(err)
	}
	activity := string(fields["activity"])
	var counts map[string]json.RawMessage
	if err := json.Unmarshal(fields["activity"], &counts); err != nil {
		t.Fatal(err)
	}
	checkActivity := func(name, value string, valid bool) {
		t.Helper()
		check(name, strings.Replace(a, activity, value, 1), valid)
	}
	checkFields := func(object string, fields map[string]json.RawMessage, check func(string, string, bool)) {
		t.Helper()
		for key, value := range fields {
			name := `"` + key + `":`
			escaped := fmt.Sprintf(`"\u%04x%s":`, key[0], key[1:])
			pair := name + string(value)
			rest := maps.Clone(fields)
			delete(rest, key)
			omitted, err := json.Marshal(rest)
			if err != nil {
				t.Fatal(err)
			}
			check(key+" omitted", string(omitted), false)
			check(key+" reordered", string(omitted[:len(omitted)-1])+","+pair+"}", true)
			check(key+" escaped", strings.Replace(object, name, escaped, 1), true)
			check(key+" duplicate", strings.Replace(object, pair, pair+","+pair, 1), false)
			check(key+" escaped duplicate", strings.Replace(object, name, pair+","+escaped, 1), false)
			check(key+" alias", strings.Replace(object, name, strings.ToUpper(name), 1), false)
			check(key+" null", strings.Replace(object, pair, name+" null ", 1), false)
			check(key+" recovery", object, true)
		}
	}
	checkFields(a, fields, check)
	checkFields(activity, counts, checkActivity)
	// Keep the top-level key order fixed. These are all valid JSON values,
	// including the ones that fail type checks or the report contract.
	for _, tc := range []struct {
		key, value string
		valid      bool
	}{
		{"images", fmt.Sprint(math.MaxInt), true},
		{"images", "9223372036854775808", false},
		{"processes", "-1", false},
		{"schema", `"1"`, false},
		{"client_version", "1e0", false},
		{"signals_observed", " 0 ", true},
		{"signals_observed", "-0", false},
		{"signals_observed", "18446744073709551616", false},
		{"instructions", "18446744073709551615", true},
		{"instructions", "18446744073709551616", false},
		{"instructions", `"230486382"`, false},
		{"rep_entries", "6.0", false},
		{"unsupported_rep_entries", "false", false},
		{"complete", " true\t", true},
		{"complete", "false", false},
		{"rep_bytes_enabled", `"true"`, false},
		{"target_libc_attested", "0", false},
		{"integrity_verified", " false ", true},
		{"integrity_verified", "true", false},
		{"integrity_verified", `"false"`, false},
		{"family", `"\u0063pp"`, true},
		{"family", `"\\u0063pp"`, false},
		{"family", `["cpp"]`, false},
	} {
		prefix := fmt.Sprintf("%q:", tc.key)
		text := strings.Replace(a, prefix+string(fields[tc.key]), prefix+tc.value, 1)
		if text == a {
			t.Fatalf("unchanged scalar %s", tc.key)
		}
		check(tc.key+" = "+tc.value, text, tc.valid)
		if !tc.valid {
			check(tc.key+" recovery", b, true)
		}
	}
	for _, value := range []string{"-0", "-1", "1.0", "1e1", "01", `"0"`, "false", "{}", "[]",
		"18446744073709551615", "18446744073709551616", strings.Repeat("9", 100), `0,"unexpected":0`} {
		checkActivity("bad count "+value, strings.Replace(activity, `"changes":3628`, `"changes":`+value, 1), false)
	}
	checkActivity("duplicate replacing required key", strings.Replace(activity, `"regions":`, `"changes":`, 1), false)
	checkActivity("whitespace", strings.Replace(activity, `"blocks":56278`, `"blocks" : 56278 `, 1), true)
	checkActivity("cross-field", strings.Replace(activity, `"bounded_hops":628`, `"bounded_hops":738`, 1), false)
	checkActivity("next row", strings.Replace(activity, `"bounded_hops":628`, `"bounded_hops":627`, 1), true)
	check("recovery", a, true)
	for _, bad := range []string{
		a[:len(a)-1] + `,"extra":false}`, a + a, a[:len(a)-1],
		strings.Replace(a, `"cpu_time_conversion":null`, `"cpu_time_conversion":{"a":0,"metric":0}`, 1),
		strings.Replace(a, `"locality":{`, `"locality":{"version":1,`, 1),
		strings.Replace(a, `"cpp"`, `"\ud800"`, 1),
		strings.Replace(a, "cpp", "\xff", 1),
	} {
		check("malformed", bad, false)
		check("recovery", a, true)
	}
	// Cycle through more distinct objects than the cache holds. A hit
	// must still check totals against the rest of this report.
	for _, count := range []int{1, 2, 3, 1992, 2992, 1, 1992, 0, 2992} {
		text := strings.Replace(b, `"stos_stream_bytes":2992`, fmt.Sprintf(`"stos_stream_bytes":%d`, count), 1)
		check("counter", text, true)
		check("inconsistent", strings.Replace(text, `"rep_bytes":3624`, `"rep_bytes":3623`, 1), false)
	}
	padded := strings.Replace(b, `"rep_locality":{`, `"rep_locality":{`+strings.Repeat(" ", 1<<16), 1)
	check("padded", padded, true)
	check("unpadded", b, true)
	for _, cached := range d.repLocality.recent {
		if len(cached.raw) > 1024 {
			t.Fatal("retained a padded object")
		}
	}
}

func TestCompactV15Activity(t *testing.T) {
	sample := v15Samples(t)["median/192000/1/0/two_multisets"]
	var report durante.Report
	if err := json.Unmarshal(sample, &report); err != nil {
		t.Fatal(err)
	}
	// Give all five fields with optional wire presence distinct values.
	want := report.Activity
	*want.PeriodicChanges, *want.WriteEvictions, *want.OverlappedDivides = 9, 13, 5
	want.Blocks = ^uint64(0)
	worker, err := json.Marshal(want)
	if err != nil {
		t.Fatal(err)
	}
	var sorted map[string]json.RawMessage
	if err := json.Unmarshal(worker, &sorted); err != nil {
		t.Fatal(err)
	}
	archive, err := json.Marshal(sorted)
	if err != nil {
		t.Fatal(err)
	}
	first, second := compactV15Activity(worker), compactV15Activity(archive)
	clear(worker)
	clear(archive)
	if !reflect.DeepEqual(first, want) || !reflect.DeepEqual(second, want) {
		t.Fatalf("worker %+v, archive %+v, want %+v", first, second, want)
	}
	*first.WriteEvictions = 0
	if *second.WriteEvictions != *want.WriteEvictions {
		t.Fatal("activity values shared between reports")
	}
}

func BenchmarkV15DecoderStream(b *testing.B) {
	samples := v15Samples(b)
	reports := [][]byte{
		compactV15Sample(b, samples["median/192000/1/0/two_multisets"]),
		compactV15Sample(b, samples["jumps/90000/0/1/deque"]),
	}
	for i, name := range []string{"repeated", "alternating"} {
		b.Run(name, func(b *testing.B) {
			var d V15Decoder
			b.ReportAllocs()
			n := 0
			for b.Loop() {
				if _, err := d.Simulate(reports[n%(i+1)], 32); err != nil {
					b.Fatal(err)
				}
				n++
			}
		})
	}
}
