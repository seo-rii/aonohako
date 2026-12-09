package durante

import (
	"path/filepath"
	"slices"
	"sync"
	"time"
)

// Linux stamps changes from a coarse clock, so two changes within one tick
// can leave the same change time. A path changed at least this long before a
// verification began therefore gets a later change time from any change after
// that verification began.
const installationSettled = time.Second

// The clock compared with change times; tests move it.
var installationNow = time.Now

// installationCache keeps the last verified snapshot with the metadata of
// every path the verification read or checked. A later snapshot whose paths
// all still have exactly that metadata reuses the verified identity instead of
// reading and hashing the same bytes again; any other state verifies afresh.
var installationCache struct {
	sync.Mutex
	drrun    string
	client   string
	state    []installationFileState
	identity InstallationIdentity
	valid    bool
}

func installationPaths(cfg Config) []string {
	root := filepath.Dir(filepath.Dir(cfg.Drrun))
	return []string{root, filepath.Join(root, "bin64"), filepath.Join(root, "lib64"),
		filepath.Join(root, "lib64/release"), filepath.Join(root, ".durante-runtime.json"),
		filepath.Join(root, filepath.FromSlash(releaseCore)), cfg.Drrun, cfg.Client}
}

func installationState(cfg Config) ([]installationFileState, bool) {
	paths := installationPaths(cfg)
	state := make([]installationFileState, len(paths))
	for i, path := range paths {
		var ok bool
		if state[i], ok = statInstallationPath(path); !ok {
			return nil, false
		}
	}
	return state, true
}

func snapshotInstallation(cfg Config) (InstallationIdentity, error) {
	started := installationNow()
	before, known := installationState(cfg)
	if known {
		installationCache.Lock()
		hit := installationCache.valid && installationCache.drrun == cfg.Drrun &&
			installationCache.client == cfg.Client && slices.Equal(installationCache.state, before)
		identity := installationCache.identity
		installationCache.Unlock()
		if hit {
			return identity, nil
		}
	}
	identity, err := verifyInstallation(cfg)
	if err != nil || !known {
		return identity, err
	}
	// Keep only a verification that no change overlapped, of paths whose last
	// change is old enough that the next one is distinguishable.
	for _, state := range before {
		if !state.changedAt().Before(started.Add(-installationSettled)) {
			return identity, nil
		}
	}
	if after, ok := installationState(cfg); ok && slices.Equal(after, before) {
		installationCache.Lock()
		installationCache.drrun, installationCache.client = cfg.Drrun, cfg.Client
		installationCache.state = before
		installationCache.identity, installationCache.valid = identity, true
		installationCache.Unlock()
	}
	return identity, nil
}
