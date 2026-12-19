package durante

import (
	"bytes"
	"encoding/json"
	"strconv"
	"unicode/utf16"
	"unicode/utf8"
)

// ValidJSONText checks syntax and Unicode for raw events and validation
// manifests. encoding/json silently replaces lone UTF-16 surrogates with
// U+FFFD. JSON syntax validation bounds the escape lengths used below.
func ValidJSONText(data []byte) bool {
	if !utf8.Valid(data) || !json.Valid(data) {
		return false
	}
	if bytes.IndexByte(data, '\\') < 0 {
		return true
	}
	for i := 0; i < len(data); i++ {
		if data[i] != '\\' {
			continue
		}
		i++
		if data[i] != 'u' {
			continue
		}
		first, _ := strconv.ParseUint(string(data[i+1:i+5]), 16, 16)
		i += 4
		if !utf16.IsSurrogate(rune(first)) {
			continue
		}
		if i+6 >= len(data) || !bytes.HasPrefix(data[i+1:], []byte(`\u`)) {
			return false
		}
		second, _ := strconv.ParseUint(string(data[i+3:i+7]), 16, 16)
		if utf16.DecodeRune(rune(first), rune(second)) == utf8.RuneError {
			return false
		}
		i += 6
	}
	return true
}
