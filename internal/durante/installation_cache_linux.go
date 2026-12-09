//go:build linux

package durante

import (
	"time"

	"golang.org/x/sys/unix"
)

// installationFileState names one inode version: any change of its contents,
// owner, mode or a replacement at the same path changes at least one field
// once the previous change time is older than the kernel's timestamp
// granularity (see installationSettled). Writes and attribute changes update
// the change time, which an unprivileged process cannot set.
type installationFileState struct {
	dev, ino, size      uint64
	mode, uid, gid      uint32
	mtimeSec, mtimeNsec int64
	ctimeSec, ctimeNsec int64
}

func (s installationFileState) changedAt() time.Time { return time.Unix(s.ctimeSec, s.ctimeNsec) }

func statInstallationPath(path string) (installationFileState, bool) {
	var st unix.Stat_t
	if unix.Lstat(path, &st) != nil {
		return installationFileState{}, false
	}
	return installationFileState{dev: st.Dev, ino: st.Ino, size: uint64(st.Size), mode: st.Mode, uid: st.Uid,
		gid: st.Gid, mtimeSec: st.Mtim.Sec, mtimeNsec: st.Mtim.Nsec, ctimeSec: st.Ctim.Sec,
		ctimeNsec: st.Ctim.Nsec}, true
}
