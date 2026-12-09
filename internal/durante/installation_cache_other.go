//go:build !linux

package durante

import "time"

type installationFileState struct{}

func (installationFileState) changedAt() time.Time { return time.Time{} }

// Without inode metadata every snapshot reads and hashes the installation.
func statInstallationPath(string) (installationFileState, bool) {
	return installationFileState{}, false
}
