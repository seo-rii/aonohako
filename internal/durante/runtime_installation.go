package durante

import (
	"bytes"
	"crypto/sha256"
	"debug/elf"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
)

const runtimeSourceCommit = "6847bb210bea0ca11d1bf47704383d6a075da490"
const runtimeSourceSHA256 = "e2b7d3f1917ff64e644b81efd96a610a3c622f4857c75593fef5d5e581c231f6"

// Updated with the reviewed runtime patch. This is installation consistency,
// not a signature or attestation against an adversarial image administrator.
const legacyRuntimePatchSHA256 = "59fc79b5055a0c42b463703768891f0a10199ef1135d43028826c8c3894bab7c"
const legacyRuntimeCodeReplayPatchSHA256 = "391cd6f5e35dcbda372cab5dd98fa40a5b2a41effda52ecfce9afa945acb249b"
const v12RuntimePatchSHA256 = "8b82ea0b82b3bfdfa3cf92a5fb46e4a9cc457fc4e52747412adfbcbf18b70251"
const v13RuntimePatchSHA256 = "bc899631e407d25e36bccdee29cf9a8451f479ea925a0f5d3d59781f9cf0e159"
const v12RuntimeCodeReplayPatchSHA256 = "aad0137aadca8a0932ca22f67ea95260880eb6bb93a229fd540c01241dc80d9d"
const v14RuntimeCodeReplayPatchSHA256 = "3f4ba63903ba7fa008ef6e31bbff7cb3f6033b153e7131e35f7ab73b254b44d7"
const v14r1RuntimeCodeReplayPatchSHA256 = "f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b"
const archivedV5V6CodeReplayPatchSHA256 = "aad9b561fb89e09d52d7a765124226659b8dbd8b886da61bc73d15fde28b5b72"
const stockReleaseSHA256 = "9181f594aeeed921f44d572aebf429069f5f1e33a01f95b4ae32a100bf48788c"
const releaseCore = "lib64/release/libdynamorio.so"

const (
	engineProfileV7  = "dynamorio-11.3-durante-v7-vm32m"
	sourceCommitV7   = "41743068ef9070b6e04195bf7822c5ee513660ff"
	engineProfileV8  = "dynamorio-11.3-durante-v8-vm32m"
	sourceCommitV8   = "614761c18d4735f00e93667c74c099cfdb2800c7"
	engineProfileV9  = "dynamorio-11.3-durante-v9-vm32m"
	sourceCommitV9   = "27954247e094e682a7cf47504ff13682f970469a"
	engineProfileV10 = "dynamorio-11.3-durante-v10-vm32m"
	sourceCommitV10  = "191858a02666c1406b871e4974b9072b2c91bb34"
	engineProfileV11 = "dynamorio-11.3-durante-v11-vm32m"
	sourceCommitV11  = "74d9188f9fd86c75f079277e6e5278b379a0a1d7"
	engineProfileV12 = "dynamorio-11.3-durante-v12-vm32m"
	sourceCommitV12  = "b43685c76b94a365886031359b032899b009cd1b"
	engineProfileV13 = "dynamorio-11.3-durante-v13-vm32m"
	sourceCommitV13  = "6b4d74f248235f8f616aa5b8e151ca0db5a029de"
	engineProfileV14 = "dynamorio-11.3-durante-v14-vm32m"
	sourceCommitV14  = "15d41bd3aebf155174dc8a94175871ea7726f61f"

	engineProfileV14R1 = "dynamorio-11.3-durante-v14r1-vm32m"
	sourceCommitV14R1  = "9cdb2c3155a4dc311f546da4d97bc26c97b726ed"

	engineProfileV15 = "dynamorio-11.3-durante-v15-vm32m"
	sourceCommitV15  = "5d64073ea5b93b946d93f528f6c0e0e454d5f05c"

	engineProfileV15R1 = "dynamorio-11.3-durante-v15r1-vm32m"
	sourceCommitV15R1  = "cd71462ab02c2a8e50475dce5c98bd3a624fe526"
)

// InstallationIdentity is reproducibility metadata from the trusted runner.
// Matching hashes do not attest application counters or an adversarial host.
type InstallationIdentity struct {
	SourceCommit        string `json:"source_commit"`
	RuntimeSourceCommit string `json:"runtime_source_commit"`
	RuntimePatchSHA256  string `json:"runtime_patch_sha256"`
	// Absent only in historical identities. Reading those records does not
	// qualify their installation for the current execution profile.
	RuntimeCodeReplayPatchSHA256 string `json:"runtime_code_replay_patch_sha256,omitempty"`
	LauncherSHA256               string `json:"launcher_sha256"`
	ClientSHA256                 string `json:"client_sha256"`
	CoreSHA256                   string `json:"release_core_sha256"`
	Unchanged                    bool   `json:"unchanged_before_after"`
}

func (i *InstallationIdentity) UnmarshalJSON(data []byte) error {
	fields, err := manifestObject(data)
	if err != nil {
		return err
	}
	keys := []string{"source_commit", "runtime_source_commit", "runtime_patch_sha256", "launcher_sha256", "client_sha256", "release_core_sha256", "unchanged_before_after"}
	_, hasReplayPatch := fields["runtime_code_replay_patch_sha256"]
	if hasReplayPatch {
		keys = append(keys, "runtime_code_replay_patch_sha256")
	}
	if len(fields) != len(keys) {
		return fmt.Errorf("invalid installation identity fields")
	}
	for _, key := range keys {
		value, ok := fields[key]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return fmt.Errorf("missing installation identity field")
		}
	}
	type plain InstallationIdentity
	var decoded plain
	if err := json.Unmarshal(data, &decoded); err != nil {
		return err
	}
	if hasReplayPatch && decoded.RuntimeCodeReplayPatchSHA256 == "" {
		return fmt.Errorf("empty installation replay patch field")
	}
	*i = InstallationIdentity(decoded)
	return nil
}

func (r *Report) ValidInstallationIdentity() bool {
	return r != nil && r.EngineProfile == EngineProfile && r.Installation.validForSource(SourceCommit, RuntimePatchSHA256, RuntimeCodeReplayPatchSHA256)
}

// ValidShadowInstallationIdentity checks archived observations against the
// installation pinned by the worker that emitted their engine profile.
func (r *Report) ValidShadowInstallationIdentity() bool {
	if r == nil {
		return false
	}
	switch r.EngineProfile {
	case engineProfileV15R1:
		return r.Installation.validForSource(sourceCommitV15R1, v13RuntimePatchSHA256, v14r1RuntimeCodeReplayPatchSHA256)
	case engineProfileV15:
		return r.Installation.validForSource(sourceCommitV15, v13RuntimePatchSHA256, v14RuntimeCodeReplayPatchSHA256)
	case engineProfileV14R1:
		return r.Installation.validForSource(sourceCommitV14R1, v13RuntimePatchSHA256, v14r1RuntimeCodeReplayPatchSHA256)
	case engineProfileV14:
		return r.Installation.validForSource(sourceCommitV14, v13RuntimePatchSHA256, v14RuntimeCodeReplayPatchSHA256)
	case engineProfileV13:
		return r.Installation.validForSource(sourceCommitV13, v13RuntimePatchSHA256, v12RuntimeCodeReplayPatchSHA256)
	case engineProfileV12:
		return r.Installation.validForSource(sourceCommitV12, v12RuntimePatchSHA256, v12RuntimeCodeReplayPatchSHA256)
	case engineProfileV11:
		return r.Installation.validForSource(sourceCommitV11, legacyRuntimePatchSHA256, legacyRuntimeCodeReplayPatchSHA256)
	case engineProfileV10:
		return r.Installation.validForSource(sourceCommitV10, legacyRuntimePatchSHA256, legacyRuntimeCodeReplayPatchSHA256)
	case engineProfileV9:
		return r.Installation.validForSource(sourceCommitV9, legacyRuntimePatchSHA256, legacyRuntimeCodeReplayPatchSHA256)
	case engineProfileV8:
		return r.Installation.validForSource(sourceCommitV8, legacyRuntimePatchSHA256, legacyRuntimeCodeReplayPatchSHA256)
	case engineProfileV7:
		return r.Installation.validForSource(sourceCommitV7, legacyRuntimePatchSHA256, legacyRuntimeCodeReplayPatchSHA256)
	case "dynamorio-11.3-durante-v6-vm32m":
		return r.Installation.validForSource("238193f90f5896b300563180e7939088ac8c346c", legacyRuntimePatchSHA256, archivedV5V6CodeReplayPatchSHA256)
	case "dynamorio-11.3-durante-v5-vm32m":
		// The first worker with shadow support used the same runtime patches
		// as v6 and a client that did not emit latency bounds.
		return r.LatencyBound == nil && r.Installation.validForSource("4016b33fc69b93d36a13efbd00953213b8f6317f", legacyRuntimePatchSHA256, archivedV5V6CodeReplayPatchSHA256)
	default:
		return false
	}
}

func (i *InstallationIdentity) validForSource(commit, patch, replayPatch string) bool {
	if i == nil || !i.Unchanged || i.SourceCommit != commit || i.RuntimeSourceCommit != runtimeSourceCommit || i.RuntimePatchSHA256 != patch || i.RuntimeCodeReplayPatchSHA256 != replayPatch {
		return false
	}
	for _, digest := range []string{i.LauncherSHA256, i.ClientSHA256, i.CoreSHA256} {
		decoded, err := hex.DecodeString(digest)
		if err != nil || len(decoded) != sha256.Size || hex.EncodeToString(decoded) != digest {
			return false
		}
	}
	return i.CoreSHA256 != stockReleaseSHA256
}

// verifyInstallation reads and hashes the installation (see snapshotInstallation).
func verifyInstallation(cfg Config) (InstallationIdentity, error) {
	core, err := verifyRuntimeInstallation(cfg.Drrun)
	if err != nil {
		return InstallationIdentity{}, err
	}
	identity := InstallationIdentity{SourceCommit: SourceCommit, RuntimeSourceCommit: runtimeSourceCommit,
		RuntimePatchSHA256: RuntimePatchSHA256, RuntimeCodeReplayPatchSHA256: RuntimeCodeReplayPatchSHA256, CoreSHA256: core}
	launcher, err := installationFile(cfg.Drrun, 64<<20)
	if err != nil {
		return InstallationIdentity{}, err
	}
	client, err := installationFile(cfg.Client, 64<<20)
	if err != nil {
		return InstallationIdentity{}, err
	}
	if err := verifyClientSource(client); err != nil {
		return InstallationIdentity{}, err
	}
	identity.LauncherSHA256 = fmt.Sprintf("%x", sha256.Sum256(launcher))
	identity.ClientSHA256 = fmt.Sprintf("%x", sha256.Sum256(client))
	return identity, nil
}

// From v8 on, the selected DSO must carry its reviewed source commit even
// when the operator overrides the client path. Existing v7 packages have no marker.
func verifyClientSource(data []byte) error {
	file, err := elf.NewFile(bytes.NewReader(data))
	if err != nil || file.Class != elf.ELFCLASS64 || file.Machine != elf.EM_X86_64 || file.Type != elf.ET_DYN {
		return fmt.Errorf("durante requires a Linux x86-64 ELF shared client")
	}
	found := false
	for _, section := range file.Sections {
		if section.Name != ".durante.source" {
			continue
		}
		if found || section.Type != elf.SHT_PROGBITS || section.Flags != 0 || section.Size != uint64(len(SourceCommit)) {
			return fmt.Errorf("invalid durante client source marker")
		}
		found = true
		source, err := section.Data()
		if err != nil || string(source) != SourceCommit {
			return fmt.Errorf("durante client source does not match %s", EngineProfile)
		}
	}
	if !found && EngineProfile != engineProfileV7 {
		return fmt.Errorf("durante client source marker is missing for %s", EngineProfile)
	}
	return nil
}

// manifestObject rejects duplicate fields before decoding security-relevant
// objects; json.Unmarshal alone would silently accept the last duplicate.
func manifestObject(data []byte) (map[string]json.RawMessage, error) {
	d := json.NewDecoder(bytes.NewReader(data))
	token, err := d.Token()
	if err != nil || token != json.Delim('{') {
		return nil, fmt.Errorf("invalid runtime manifest object")
	}
	result := map[string]json.RawMessage{}
	for d.More() {
		token, err = d.Token()
		if err != nil {
			return nil, err
		}
		key, ok := token.(string)
		if !ok {
			return nil, fmt.Errorf("invalid runtime manifest field")
		}
		if _, ok := result[key]; ok {
			return nil, fmt.Errorf("duplicate runtime manifest field")
		}
		var raw json.RawMessage
		if err := d.Decode(&raw); err != nil {
			return nil, err
		}
		result[key] = raw
	}
	if token, err = d.Token(); err != nil || token != json.Delim('}') {
		return nil, fmt.Errorf("invalid runtime manifest end")
	}
	if _, err = d.Token(); err != io.EOF {
		return nil, fmt.Errorf("trailing runtime manifest data")
	}
	return result, nil
}

func installationFile(path string, maximum int64) ([]byte, error) {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0022 != 0 || info.Size() <= 0 || info.Size() > maximum {
		return nil, fmt.Errorf("runtime installation file is unavailable, unsafe or oversized")
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := readExactSize(f, info.Size())
	if err != nil {
		return nil, fmt.Errorf("runtime installation %w", err)
	}
	return data, nil
}

// Callers have checked a positive regular-file size against their own bound.
func readExactSize(r io.Reader, size int64) ([]byte, error) {
	// One extra byte detects growth after stat. EOF on exactly size bytes
	// verifies the same length even when a read returns data and EOF together.
	data := make([]byte, size+1)
	for n := 0; n < len(data); {
		count, err := r.Read(data[n:])
		n += count
		if err == io.EOF && int64(n) == size {
			return data[:n:n], nil
		}
		if err != nil || count == 0 {
			break
		}
	}
	return nil, fmt.Errorf("file changed or exceeds bound")
}

// verifyRuntimeInstallation checks the pinned builder inputs and actual release
// core selected by the fixed Wrap arguments. Debug symbols and unused profiles
// are not scanned on every execution. Deployments must keep this operator-owned
// installation immutable while the service runs.
func verifyRuntimeInstallation(drrun string) (string, error) {
	if filepath.Base(drrun) != "drrun" || filepath.Base(filepath.Dir(drrun)) != "bin64" {
		return "", fmt.Errorf("durante requires its installed bin64/drrun launcher")
	}
	root := filepath.Dir(filepath.Dir(drrun))
	for _, directory := range []string{root, filepath.Join(root, "bin64"), filepath.Join(root, "lib64"), filepath.Join(root, "lib64/release")} {
		info, err := os.Lstat(directory)
		if err != nil || !info.IsDir() || info.Mode().Perm()&0022 != 0 {
			return "", fmt.Errorf("durante runtime directory is unavailable or writable")
		}
	}
	data, err := installationFile(filepath.Join(root, ".durante-runtime.json"), 65536)
	if err != nil {
		return "", err
	}
	manifest, err := manifestObject(data)
	if err != nil {
		return "", err
	}
	var schema int
	if json.Unmarshal(manifest["schema"], &schema) != nil || schema != 1 {
		return "", fmt.Errorf("unsupported runtime manifest schema")
	}
	inputs, err := manifestObject(manifest["inputs"])
	if err != nil {
		return "", err
	}
	for key, want := range map[string]string{"source_commit": runtimeSourceCommit, "source_sha256": runtimeSourceSHA256, "patch_sha256": RuntimePatchSHA256, "code_replay_patch_sha256": RuntimeCodeReplayPatchSHA256} {
		var got string
		if json.Unmarshal(inputs[key], &got) != nil || got != want {
			return "", fmt.Errorf("durante runtime input %s does not match the reviewed pin", key)
		}
	}
	var recipe int
	if json.Unmarshal(inputs["recipe"], &recipe) != nil || recipe != 1 {
		return "", fmt.Errorf("unsupported runtime build recipe")
	}
	artifacts, err := manifestObject(manifest["artifacts"])
	if err != nil {
		return "", err
	}
	var expected string
	if json.Unmarshal(artifacts[releaseCore], &expected) != nil || len(expected) != 64 || expected == stockReleaseSHA256 {
		return "", fmt.Errorf("durante requires a recorded patched release core")
	}
	digest, err := hex.DecodeString(expected)
	if err != nil || len(digest) != sha256.Size || hex.EncodeToString(digest) != expected {
		return "", fmt.Errorf("invalid runtime core digest")
	}
	corePath := filepath.Join(root, filepath.FromSlash(releaseCore))
	info, err := os.Lstat(corePath)
	if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0022 != 0 || info.Size() <= 0 || info.Size() > 64<<20 {
		return "", fmt.Errorf("durante runtime core is unavailable, unsafe or oversized")
	}
	core, err := os.Open(corePath)
	if err != nil {
		return "", err
	}
	defer core.Close()
	hash := sha256.New()
	size, err := io.Copy(hash, io.LimitReader(core, (64<<20)+1))
	if err != nil || size != info.Size() {
		return "", fmt.Errorf("durante runtime core changed during verification")
	}
	if !bytes.Equal(hash.Sum(nil), digest) {
		return "", fmt.Errorf("durante runtime release core hash mismatch")
	}
	return expected, nil
}
