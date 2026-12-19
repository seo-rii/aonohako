//go:build !durante_v12 && !durante_v13 && !durante_v14 && !durante_v14r1 && !durante_v15 && !durante_v15r1

package durante

// Runtime source patch digests for this worker's selected installation.
const RuntimePatchSHA256 = legacyRuntimePatchSHA256
const RuntimeCodeReplayPatchSHA256 = legacyRuntimeCodeReplayPatchSHA256
