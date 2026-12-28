package service

import (
	"context"
	"crypto/rand"
	"errors"
	"io"
	"io/fs"
	"sync"
	"time"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
	"github.com/chekrzk/Hydroisomerization/Go/internal/version"
	"github.com/rs/zerolog"
)

type Repository interface {
	Prepare(string, domain.Params) (string, error)
	Finish(domain.Job) error
	History() ([]domain.Job, error)
	Open(string, string) (io.ReadSeekCloser, error)
}

// Simulation carries the effective inputs and the work to run once a slot is available.
type Simulation struct {
	Params domain.Params
	Run    func(context.Context, string) error
}

// Engine validates requests before they enter the queue.
type Engine interface {
	Defaults() domain.Params
	Prepare(domain.Params) (Simulation, error)
}

type Service struct {
	repo   Repository
	engine Engine
	log    zerolog.Logger
	slots  chan struct{}
	ctx    context.Context
	cancel context.CancelFunc
	wg     sync.WaitGroup
	mu     sync.Mutex
	jobs   []domain.Job
	active map[string]context.CancelFunc
}

func New(r Repository, runner Engine, workers int, log zerolog.Logger) (*Service, error) {
	jobs, err := r.History()
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithCancel(context.Background())
	return &Service{
		repo:   r,
		engine: runner,
		log:    log.With().Str("component", "solver").Logger(),
		slots:  make(chan struct{}, workers),
		jobs:   jobs,
		active: make(map[string]context.CancelFunc),
		ctx:    ctx,
		cancel: cancel,
	}, nil
}

func (s *Service) Close() {
	s.mu.Lock()
	s.cancel()
	s.mu.Unlock()
	s.wg.Wait()
}

func (s *Service) Defaults() domain.Params { return s.engine.Defaults() }

func (s *Service) List() []domain.Job {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]domain.Job{}, s.jobs...)
}

func (s *Service) Cancel(id string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	if stop := s.active[id]; stop != nil {
		stop()
		return true
	}
	return false
}

func (s *Service) Open(id, name string) (io.ReadSeekCloser, error) {
	for _, j := range s.List() {
		if j.ID == id && (j.Status == "done" || name == "solver.log" && j.Status == "failed") {
			f, err := s.repo.Open(id, name)
			if name == "performance.csv" && errors.Is(err, fs.ErrNotExist) {
				return s.legacyPerformance(j)
			}
			return f, err
		}
	}
	return nil, fs.ErrNotExist
}

func (s *Service) Submit(p domain.Params) (domain.Job, error) {
	simulation, err := s.engine.Prepare(p)
	if err != nil {
		return domain.Job{}, err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.active) >= 64 || s.ctx.Err() != nil {
		return domain.Job{}, errors.New("очередь временно недоступна")
	}
	id := time.Now().UTC().Format("20060102-150405") + "-" + rand.Text()[:10]
	j := domain.Job{ID: id, Params: simulation.Params, Status: "queued", AppVersion: version.Number}
	s.jobs = append([]domain.Job{j}, s.jobs...)
	ctx, stop := context.WithCancel(s.ctx)
	s.active[id] = stop
	s.log.Debug().Str("id", id).Msg("Queued")
	s.wg.Add(1)
	go func() {
		defer s.wg.Done()
		defer stop()
		work := j
		err := s.execute(ctx, &work, simulation)
		if errors.Is(err, context.Canceled) {
			work.Status = "cancelled"
			s.log.Info().Str("id", id).Msg("Calculation cancelled")
		} else if err != nil {
			work.Status = "failed"
			work.Error = err.Error()
			s.log.Error().Str("id", id).Err(err).Msg("calculation failed")
		}
		s.update(work, true)
	}()
	return j, nil
}

func (s *Service) update(job domain.Job, final bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i, j := range s.jobs {
		if j.ID == job.ID {
			s.jobs[i] = job
			break
		}
	}
	if final {
		delete(s.active, job.ID)
	}
}

func (s *Service) execute(ctx context.Context, j *domain.Job, simulation Simulation) error {
	select {
	case s.slots <- struct{}{}:
		defer func() { <-s.slots }()
	case <-ctx.Done():
		return ctx.Err()
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	j.Status = "running"
	s.update(*j, false)
	dir, err := s.repo.Prepare(j.ID, j.Params)
	if err != nil {
		return err
	}
	s.log.Info().Str("id", j.ID).Int("cells", j.Params.Cells).
		Str("model_version", j.Params.ModelVersion).Float64("temperature_c", j.Params.TemperatureC).Float64("radius_mm", j.Params.RadiusMM).Msg("Calculation started")
	start := time.Now()
	if err = simulation.Run(ctx, dir); err != nil {
		return err
	}
	if err = ctx.Err(); err != nil {
		return err
	}
	j.Status = "done"
	if err = s.repo.Finish(*j); err != nil {
		return err
	}
	s.log.Info().Str("id", j.ID).Dur("elapsed_ms", time.Since(start)).Str("dir", dir).Msg("Calculation completed")
	return nil
}
