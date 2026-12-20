package reference

import (
	"bytes"
	"encoding/json"
	"strconv"

	"aonohako/internal/durante"
)

// The first valid object supplies the key order. Reuse only its names,
// never the destinations. A changed layout must pass the general decoder.
func (d *V15Decoder) fields(data []byte, report *durante.Report, targets map[string]any) error {
	if len(d.order) != 0 && len(d.order) == len(targets) && d.compactFields(data, report, targets) {
		return nil
	}
	// Never mutate a saved order, even if a caller copies the decoder.
	order := make([]string, 0, len(targets))
	if err := orderedManifestFields(data, targets, &order); err != nil {
		return err
	}
	d.order = order
	return nil
}

// The caller has checked JSON syntax and Unicode. Both the worker and
// the archive emit compact JSON, but in different orders. Match exact
// separators and decode each entire value. Extra fields leave trailing
// text in a value, and nested separators leave incomplete values.
func (d *V15Decoder) compactFields(data []byte, report *durante.Report, targets map[string]any) bool {
	order := d.order
	rest, ok := bytes.CutPrefix(data, []byte(`{"`+order[0]+`":`))
	if !ok {
		return false
	}
	var activity *durante.Activity
	for i, name := range order {
		var value []byte
		if i+1 == len(order) {
			value, ok = bytes.CutSuffix(rest, []byte("}"))
		} else {
			value, rest, ok = bytes.Cut(rest, []byte(`,"`+order[i+1]+`":`))
		}
		if !ok || len(value) == 0 || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return false
		}
		switch dst := targets[name].(type) {
		case **durante.Activity:
			activity = compactV15Activity(value)
			if activity == nil {
				return false
			}
		case json.Unmarshaler:
			// The cache wrappers call json.Unmarshal on every miss.
			if err := dst.UnmarshalJSON(value); err != nil {
				return false
			}
		case *string:
			// The whole document is valid UTF-8 JSON. Require exactly one
			// unescaped string so no extra key or nested separator is consumed.
			if len(value) < 2 || value[0] != '"' || value[len(value)-1] != '"' {
				return false
			}
			body := value[1 : len(value)-1]
			if bytes.IndexByte(body, '"') >= 0 || bytes.IndexByte(body, '\\') >= 0 {
				return false
			}
			*dst = string(body)
		case *int:
			n, err := strconv.Atoi(string(value))
			if err != nil {
				return false
			}
			*dst = n
		case *uint64, **uint64:
			n, err := strconv.ParseUint(string(value), 10, 64)
			if err != nil {
				return false
			}
			if p, ok := dst.(*uint64); ok {
				*p = n
			} else {
				*dst.(**uint64) = &n
			}
		case *bool, **bool:
			var b bool
			switch string(value) {
			case "true":
				b = true
			case "false":
			default:
				return false
			}
			if p, ok := dst.(*bool); ok {
				*p = b
			} else {
				*dst.(**bool) = &b
			}
		default:
			return false
		}
	}
	// Activity can precede locality in the stream. Once both are available,
	// run the worker's own count checks before publishing the decoded value.
	// On failure the general decoder retains its original error precedence.
	samples := *report
	samples.Locality, samples.Activity = &d.locality.value, activity
	if !samples.ValidSampleCounters() {
		return false
	}
	report.Activity = activity
	return true
}

// Activity varies on almost every line. Read the complete set of unsigned
// v2 counters in either producer's order without decoding a JSON manifest
// per sample. Escaped keys and other layouts go through Activity.UnmarshalJSON.
func compactV15Activity(data []byte) *durante.Activity {
	if len(data) < 2 || data[0] != '{' || data[len(data)-1] != '}' {
		return nil
	}
	data = data[1 : len(data)-1]
	var extra [5]uint64
	a := durante.Activity{
		PeriodicChanges: &extra[0], WriteEvictions: &extra[1], LoadDelayX4: &extra[2],
		OverlappedDivides: &extra[3], BoundedHops: &extra[4],
	}
	fields := map[string]*uint64{
		`"version"`: &a.Version, `"blocks"`: &a.Blocks,
		`"branch_pairs"`: &a.BranchPairs, `"changes"`: &a.Changes,
		`"periodic_changes"`: a.PeriodicChanges, `"write_evictions"`: a.WriteEvictions,
		`"load_delay_x4"`: a.LoadDelayX4, `"overlapped_divides"`: a.OverlappedDivides,
		`"bounded_hops"`: a.BoundedHops, `"divides"`: &a.Divides, `"indirect"`: &a.Indirect,
		`"excess_x4"`: &a.ExcessX4, `"addresses"`: &a.Addresses, `"regions"`: &a.Regions,
		`"pressure_x128"`: &a.PressureX128,
	}
	for len(fields) != 0 {
		key, rest, ok := bytes.Cut(data, []byte(":"))
		dst := fields[string(key)]
		if !ok || dst == nil {
			return nil
		}
		raw, tail, more := bytes.Cut(rest, []byte(","))
		// The last field must consume the rest of the object. A uint64
		// uses at most 20 decimal digits, with no leading zeroes.
		if more != (len(fields) > 1) || len(raw) > 20 || len(raw) > 1 && raw[0] == '0' {
			return nil
		}
		n, err := strconv.ParseUint(string(raw), 10, 64)
		if err != nil {
			return nil
		}
		*dst = n
		delete(fields, string(key))
		data = tail
	}
	return &a
}
