package api

import (
	"crypto/rand"
	"encoding/hex"
	"io/fs"
	"net/http"
	"os"
	"runtime"

	"aonohako/internal/model"
)

func newWorkerInstance() string {
	var id [16]byte
	rand.Read(id[:])
	return hex.EncodeToString(id[:])
}

// Gate discovery before authentication, which may hash a signed request body.
func (s *Server) authenticatedWorkerDiscovery(next http.HandlerFunc) http.Handler {
	authenticated := s.requireAuth(next)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		if r.Method != http.MethodGet {
			writeJSONErrorMessage(w, http.StatusMethodNotAllowed, "method_not_allowed", "GET only")
			return
		}
		if r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
			writeJSONError(w, http.StatusBadRequest, "unexpected_request_body")
			return
		}
		if !s.canAttestWorker() {
			writeJSONError(w, http.StatusNotFound, "unsupported_capability")
			return
		}
		authenticated.ServeHTTP(w, r)
	})
}

func (s *Server) workerInstanceDiscovery(w http.ResponseWriter, _ *http.Request) {
	writeWorkerInstance(w, s.workerInstance, os.DirFS("/proc"))
}

func writeWorkerInstance(w http.ResponseWriter, instance string, proc fs.FS) {
	w.Header().Set(model.WorkerInstanceHeader, instance)
	if runtime.GOOS == "linux" && runtime.GOARCH == "amd64" {
		if profile := workerClockProfile(proc); profile != "" {
			w.Header().Set(model.WorkerClockProfileHeader, profile)
		}
	}
	w.WriteHeader(http.StatusNoContent)
}

// Check on the process that will execute the submission, before run admission.
func (s *Server) checkWorkerInstance(w http.ResponseWriter, r *http.Request, required bool) bool {
	values := r.Header.Values(model.WorkerInstanceHeader)
	if !required && len(values) == 0 {
		return true
	}
	w.Header().Set("Cache-Control", "no-store")
	if !s.canAttestWorker() {
		writeJSONError(w, http.StatusBadRequest, "unsupported_capability")
		return false
	}
	if len(values) == 0 {
		writeJSONError(w, http.StatusPreconditionRequired, "worker_instance_required")
		return false
	}
	if len(values) != 1 || len(values[0]) != 32 {
		writeJSONError(w, http.StatusBadRequest, "invalid_worker_instance")
		return false
	}
	for _, c := range values[0] {
		if (c < '0' || c > '9') && (c < 'a' || c > 'f') {
			writeJSONError(w, http.StatusBadRequest, "invalid_worker_instance")
			return false
		}
	}
	w.Header().Set(model.WorkerInstanceHeader, s.workerInstance)
	if values[0] != s.workerInstance {
		writeJSONError(w, http.StatusPreconditionFailed, "worker_instance_changed")
		return false
	}
	return true
}
