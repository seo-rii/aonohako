//go:build !linux

package execute

import (
	"errors"
	"os"
)

func newCommunicationSeedFile(string, int, int) (*os.File, error) {
	return nil, errors.New("match seed descriptors require Linux")
}
