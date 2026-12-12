package main

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"fmt"
	"os"

	"aonohako/internal/compile"
	"aonohako/internal/gccbundletest"
	"aonohako/internal/model"
)

// An image with a GCC bundle twin must reproduce the browser bundle's
// executables through the real /compile path, sandbox included. Images
// without a twin have nothing to check.
func runGCCBundleTwinRegression(baseURL string) error {
	toolchain, err := compile.LoadGCCBundleToolchain()
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return fmt.Errorf("gcc bundle twin: %w", err)
	}
	golden, err := gccbundletest.Load()
	if err != nil {
		return fmt.Errorf("gcc bundle twin: %w", err)
	}
	if toolchain.ManifestSHA256 != golden.ManifestSHA256 {
		_, _ = fmt.Fprintf(os.Stdout, "gcc bundle twin %s has no golden record; byte identity not checked\n", toolchain.ManifestSHA256)
		return nil
	}
	for _, tc := range golden.Cases {
		sources := make([]model.Source, 0, len(tc.Sources))
		for _, source := range tc.Sources {
			sources = append(sources, model.Source{Name: source.Name, DataB64: base64.StdEncoding.EncodeToString(source.Data)})
		}
		response, err := postCompileRequest(baseURL, model.CompileRequest{
			Lang:                    tc.Lang,
			Sources:                 sources,
			EntryPoint:              tc.EntryPoint,
			GCCBundleManifestSHA256: golden.ManifestSHA256,
		})
		if err != nil {
			return fmt.Errorf("gcc bundle twin %s compile request failed: %w", tc.Name, err)
		}
		if response.Status != model.CompileStatusOK || len(response.Artifacts) != 1 {
			return fmt.Errorf("gcc bundle twin %s compile failed: status=%s reason=%s stderr=%q", tc.Name, response.Status, response.Reason, response.Stderr)
		}
		data, err := base64.StdEncoding.DecodeString(response.Artifacts[0].DataB64)
		if err != nil {
			return fmt.Errorf("gcc bundle twin %s artifact: %w", tc.Name, err)
		}
		sum := sha256.Sum256(data)
		if got := hex.EncodeToString(sum[:]); got != tc.ELFSHA256 || len(data) != tc.ELFBytes {
			return fmt.Errorf("gcc bundle twin %s executable is %s (%d bytes); the browser bundle produces %s (%d bytes)", tc.Name, got, len(data), tc.ELFSHA256, tc.ELFBytes)
		}
	}
	_, _ = fmt.Fprintf(os.Stdout, "gcc bundle twin %s ok\n", toolchain.ManifestSHA256)
	return nil
}
