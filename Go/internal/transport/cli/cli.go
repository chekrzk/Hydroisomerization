// Package cli handles command selection, flags and console output.
package cli

import (
	"context"
	"flag"
	"fmt"
	"io"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
	"github.com/chekrzk/Hydroisomerization/Go/internal/version"
)

type Service interface {
	Defaults() domain.Params
	Submit(domain.Params) (domain.Job, error)
	List() []domain.Job
}

type Mode int

const (
	Web Mode = iota
	Run
	Version
)

type Command struct {
	Mode Mode
	args []string
}

func Parse(args []string) (Command, error) {
	switch {
	case len(args) == 0:
		return Command{Mode: Web}, nil
	case len(args) == 1 && (args[0] == "--version" || args[0] == "version"):
		return Command{Mode: Version}, nil
	case args[0] == "run":
		return Command{Mode: Run, args: args[1:]}, nil
	default:
		return Command{}, fmt.Errorf("usage: hydroiso [--version | run --help]")
	}
}

func PrintVersion(out io.Writer) error {
	_, err := fmt.Fprintln(out, "Hydroiso", version.Number)
	return err
}

func (c Command) Run(ctx context.Context, svc Service, dir string, stdout, stderr io.Writer) error {
	p := svc.Defaults()
	fs := flag.NewFlagSet("run", flag.ContinueOnError)
	fs.SetOutput(stderr)
	fs.StringVar(&p.ModelVersion, "model", p.ModelVersion, "V1 or V2.1")
	fs.Func("km", "V2.1 film coefficient in m/s, one number or 15 comma-separated values (C1..C15)", func(arg string) error {
		p.Km = nil
		for _, raw := range strings.Split(arg, ",") {
			k, err := strconv.ParseFloat(strings.TrimSpace(raw), 64)
			if err != nil {
				return err
			}
			p.Km = append(p.Km, k)
		}
		return nil
	})
	fs.StringVar(&p.Name, "run-name", p.Name, "run label")
	fs.Float64Var(&p.TemperatureC, "temperature-c", p.TemperatureC, "temperature in Celsius")
	fs.Float64Var(&p.PressureMPa, "pressure-mpa", p.PressureMPa, "pressure in MPa")
	fs.Float64Var(&p.RadiusMM, "radius-mm", p.RadiusMM, "radius in mm")
	fs.Float64Var(&p.Porosity, "porosity", p.Porosity, "porosity")
	fs.Float64Var(&p.Tortuosity, "tortuosity", p.Tortuosity, "tortuosity")
	fs.Float64Var(&p.H2, "y-h2", p.H2, "hydrogen mole fraction")
	fs.Float64Var(&p.C16, "y-c16", p.C16, "hexadecane mole fraction")
	fs.IntVar(&p.Cells, "radial-cells", p.Cells, "radial cells")
	fs.Float64Var(&p.End, "t-end", p.End, "end time in seconds")
	fs.Float64Var(&p.Interval, "output-interval", p.Interval, "sampling interval in seconds")
	fs.IntVar(&p.Points, "output-points", 0, "samples including both endpoints")
	fs.Float64Var(&p.MaxStep, "max-step", p.MaxStep, "maximum CVODE step in seconds")
	fs.StringVar(&p.Diffusion, "diffusion-model", p.Diffusion, "liquid_molecular or knudsen")
	if err := fs.Parse(c.args); err == flag.ErrHelp {
		return nil
	} else if err != nil {
		return err
	}
	used := map[string]bool{}
	fs.Visit(func(f *flag.Flag) { used[f.Name] = true })
	if fs.NArg() != 0 || used["output-points"] && (used["output-interval"] || p.Points < 2) {
		return fmt.Errorf("check run --help and select one output mode")
	}
	if p.ModelVersion == domain.V1 && !used["km"] {
		p.Km = nil
	}
	if used["y-h2"] && !used["y-c16"] {
		p.C16 = 1 - p.H2
	}
	if used["y-c16"] && !used["y-h2"] {
		p.H2 = 1 - p.C16
	}
	j, err := svc.Submit(p)
	if err != nil {
		return err
	}
	fmt.Fprintln(stderr, "Demo: results are not experimentally validated")
	fmt.Fprintln(stdout, filepath.Join(dir, j.ID))
	ticker := time.NewTicker(100 * time.Millisecond)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
		for _, job := range svc.List() {
			if job.ID == j.ID {
				switch job.Status {
				case "done":
					return nil
				case "failed", "cancelled":
					return fmt.Errorf("%s: %s", job.Status, job.Error)
				}
			}
		}
	}
}
