//go:build !durante_v8 && !durante_v9 && !durante_v10 && !durante_v11 && !durante_v12 && !durante_v13 && !durante_v14 && !durante_v14r1 && !durante_v15 && !durante_v15r1

package durante

// EngineProfile identifies the execution engine and client selected for this worker.
const EngineProfile = engineProfileV7

// SourceCommit pins the reviewed Durante source for EngineProfile.
const SourceCommit = sourceCommitV7
