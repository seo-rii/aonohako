//go:build durante_v14r1

package durante

// EngineProfile identifies the execution engine and client selected for this worker.
const EngineProfile = engineProfileV14R1

// SourceCommit pins the reviewed Durante source for EngineProfile.
const SourceCommit = sourceCommitV14R1

// Runtime source patch digests for this worker's selected installation.
const RuntimePatchSHA256 = v13RuntimePatchSHA256
const RuntimeCodeReplayPatchSHA256 = v14r1RuntimeCodeReplayPatchSHA256
