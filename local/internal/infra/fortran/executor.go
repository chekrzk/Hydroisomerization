// Package fortran translates model parameters into native simulations.
package fortran

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"

	"github.com/rs/zerolog"

	"github.com/chekrzk/Hydroisomerization/local/internal/config"
	"github.com/chekrzk/Hydroisomerization/local/internal/domain"
	"github.com/chekrzk/Hydroisomerization/local/internal/service"
)

type Engine struct {
	model  *config.Model
	binary string
	log    zerolog.Logger
}

func New(binary string, model *config.Model, log zerolog.Logger) (*Engine, error) {
	// Check the default case before accepting HTTP or CLI submissions.
	if _, _, err := namelist(model, model.Defaults()); err != nil {
		return nil, err
	}
	return &Engine{binary: binary, model: model, log: log.With().Str("component", "fortran").Logger()}, nil
}

func (e *Engine) Defaults() domain.Params { return e.model.Defaults() }

// Prepare validates each request synchronously. Only the worker gets to start a process.
func (e *Engine) Prepare(p domain.Params) (service.Simulation, error) {
	params, input, err := namelist(e.model, p)
	if err != nil {
		return service.Simulation{}, err
	}
	return service.Simulation{
		Params: params,
		Run: func(ctx context.Context, dir string) error {
			return e.simulate(ctx, dir, input)
		},
	}, nil
}

func (e *Engine) simulate(ctx context.Context, dir string, input []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(dir, inputFile), input, 0600); err != nil {
		return err
	}
	out, err := os.Create(filepath.Join(dir, "solver.log"))
	if err != nil {
		return err
	}
	defer out.Close()

	// Keep paths with Cyrillic characters out of Fortran's argv on Windows.
	cmd := exec.CommandContext(ctx, e.binary, "simulate", "--config", inputFile, "--output", ".")
	cmd.Dir = dir
	cmd.Stdout, cmd.Stderr = out, out
	if err = cmd.Start(); err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return fmt.Errorf("start Fortran: %w", err)
	}
	e.log.Info().Str("id", filepath.Base(dir)).Int("pid", cmd.Process.Pid).Msg("Fortran started")
	err = cmd.Wait()
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if err != nil {
		return fmt.Errorf("Fortran: %w (см. solver.log)", err)
	}
	return conversion(dir)
}
