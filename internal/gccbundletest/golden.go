// Package gccbundletest holds programs whose executable, as compiled by a
// browser GCC bundle, is recorded by SHA-256. A twin toolchain of the same
// bundle has to reproduce those bytes; the compile package's tests and
// aonohako-selftest both check that. generate.mjs produces the record from
// the bundle's WebAssembly tools and wasm-idle's compile plan.
package gccbundletest

import (
	"embed"
	"encoding/json"
	"fmt"
	"path"
)

//go:embed golden.json cases
var files embed.FS

type Source struct {
	Name string
	Data []byte
}

type Case struct {
	Name string
	// Lang is the aonohako compile language; Standard is the -std value the
	// browser request used and that the language must select.
	Lang       string
	Standard   string
	EntryPoint string
	Sources    []Source
	ELFSHA256  string
	ELFBytes   int
}

type Golden struct {
	// ManifestSHA256 identifies the bundle the hashes were produced with.
	ManifestSHA256 string
	Cases          []Case
}

func Load() (Golden, error) {
	raw, err := files.ReadFile("golden.json")
	if err != nil {
		return Golden{}, err
	}
	var record struct {
		ManifestSHA256 string `json:"manifestSha256"`
		Cases          []struct {
			Name       string   `json:"name"`
			Lang       string   `json:"lang"`
			Standard   string   `json:"standard"`
			EntryPoint string   `json:"entryPoint"`
			Sources    []string `json:"sources"`
			ELFSHA256  string   `json:"elfSha256"`
			ELFBytes   int      `json:"elfBytes"`
		} `json:"cases"`
	}
	if err := json.Unmarshal(raw, &record); err != nil {
		return Golden{}, fmt.Errorf("golden.json: %w", err)
	}
	golden := Golden{ManifestSHA256: record.ManifestSHA256}
	for _, entry := range record.Cases {
		item := Case{
			Name: entry.Name, Lang: entry.Lang, Standard: entry.Standard, EntryPoint: entry.EntryPoint,
			ELFSHA256: entry.ELFSHA256, ELFBytes: entry.ELFBytes,
		}
		for _, name := range entry.Sources {
			data, err := files.ReadFile(path.Join("cases", entry.Name, name))
			if err != nil {
				return Golden{}, err
			}
			item.Sources = append(item.Sources, Source{Name: name, Data: data})
		}
		golden.Cases = append(golden.Cases, item)
	}
	return golden, nil
}
