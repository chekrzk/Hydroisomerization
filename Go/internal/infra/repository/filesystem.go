package repository

import (
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"slices"
	"sort"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
)

type Filesystem struct{ Dir string }

var allowedFiles = []string{
	"surface_concentrations.csv",
	"external_transfer.csv",
	"film_drop.csv",
	"overall_effectiveness.csv",
	"performance.csv",
	"profiles.csv",
	"averages.csv",
	"conversion.csv",
	"reaction_rates.csv",
	"surface_fluxes.csv",
	"average_sources.csv",
	"balance_residuals.csv",
	"effective_diffusivities.csv",
	"solver_statistics.csv",
	"thiele_diagnostic.csv",
	"fortran_config.nml",
	"solver.log",
	"params.json",
}

func New(dir string) (*Filesystem, error) {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, err
	}
	return &Filesystem{dir}, nil
}

func (r *Filesystem) Prepare(id string, p domain.Params) (string, error) {
	dir := filepath.Join(r.Dir, id)
	if err := os.Mkdir(dir, 0700); err != nil {
		return "", err
	}
	raw, err := json.MarshalIndent(p, "", "  ")
	if err != nil {
		return "", err
	}
	if err = os.WriteFile(filepath.Join(dir, "params.json"), raw, 0600); err != nil {
		return "", err
	}
	return dir, nil
}

func (r *Filesystem) Open(id, name string) (io.ReadSeekCloser, error) {
	if !slices.Contains(allowedFiles, name) || !filepath.IsLocal(id) || filepath.Base(id) != id || id == "." {
		return nil, os.ErrNotExist
	}
	return os.OpenInRoot(r.Dir, filepath.Join(id, name))
}

func (r *Filesystem) History() ([]domain.Job, error) {
	dirs, err := os.ReadDir(r.Dir)
	if err != nil {
		return nil, err
	}
	var jobs []domain.Job
	for _, d := range dirs {
		if !d.IsDir() {
			continue
		}
		id := d.Name()
		f, e := os.OpenInRoot(r.Dir, filepath.Join(id, "run_complete.json"))
		if e != nil {
			continue
		}
		var job domain.Job
		e = json.NewDecoder(f).Decode(&job)
		f.Close()
		if e != nil {
			continue
		}
		if job.Params.ModelVersion == "" {
			job.Params.ModelVersion = domain.V1
		}
		job.ID = id
		job.Status = "done"
		if job.Params.Name == "" {
			job.Params.Name = id
		}
		jobs = append(jobs, job)
	}
	sort.Slice(jobs, func(i, j int) bool { return jobs[i].ID > jobs[j].ID })
	return jobs, nil
}

func (r *Filesystem) Finish(job domain.Job) error {
	dir := filepath.Join(r.Dir, job.ID)
	raw, err := json.Marshal(job)
	if err != nil {
		return err
	}
	tmp := filepath.Join(dir, "complete.tmp")
	if err = os.WriteFile(tmp, raw, 0600); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(dir, "run_complete.json"))
}
