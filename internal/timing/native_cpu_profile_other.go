//go:build !linux

package timing

import "errors"

func DisableTransparentHugePages() error {
	return errors.New("transparent hugepage process policy requires Linux")
}
