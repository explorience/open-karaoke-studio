package service

import (
	"path/filepath"

	"oks-cli/process"
)

func NewWorker(root string) *process.Process {
	return process.NewShell("worker", process.SourceWorker,
		filepath.Join(root, "backend"),
		"./run_worker.sh", nil)
}
