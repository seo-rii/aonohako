package reference

import (
	"bytes"
	"encoding/json"
)

// The first valid object supplies the key order. Reuse only its names,
// never the destinations. A changed layout must pass the general decoder.
func (d *V15Decoder) fields(data []byte, targets map[string]any) error {
	if len(d.order) != 0 && len(d.order) == len(targets) && compactV15Fields(data, targets, d.order) {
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
func compactV15Fields(data []byte, targets map[string]any, order []string) bool {
	rest, ok := bytes.CutPrefix(data, []byte(`{"`+order[0]+`":`))
	if !ok {
		return false
	}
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
		// The cache wrappers already call json.Unmarshal on every miss.
		if dst, ok := targets[name].(json.Unmarshaler); ok {
			if err := dst.UnmarshalJSON(value); err != nil {
				return false
			}
		} else if err := json.Unmarshal(value, targets[name]); err != nil {
			return false
		}
	}
	return true
}
