package repository

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
)

func TestHistoryOnlyPublishesCompletedJobs(t *testing.T) {
	repo, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	job := domain.Job{ID: "case-1", Params: domain.Params{Name: "first"}, Status: "done"}
	dir, err := repo.Prepare(job.ID, job.Params)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = os.Stat(filepath.Join(dir, "fortran_config.nml")); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("unexpected solver input", err)
	}
	if jobs, err := repo.History(); err != nil || len(jobs) != 0 {
		t.Fatal(jobs, err)
	}
	if _, err = repo.Prepare(job.ID, job.Params); !errors.Is(err, os.ErrExist) {
		t.Fatal("overwriting a job", err)
	}
	if err = repo.Finish(job); err != nil {
		t.Fatal(err)
	}
	// Files written before model selection must reopen as V1.
	job.Params.ModelVersion = domain.V1
	if jobs, err := repo.History(); err != nil || len(jobs) != 1 || !reflect.DeepEqual(jobs[0], job) {
		t.Fatal(jobs, err)
	}
	if _, err = repo.Open(job.ID, "../params.json"); err == nil {
		t.Fatal("path traversal")
	}
	if _, err = repo.Open("..", "params.json"); err == nil {
		t.Fatal("invalid job ID")
	}
}
