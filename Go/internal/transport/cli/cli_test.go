package cli

import (
	"bytes"
	"context"
	"io"
	"math"
	"path/filepath"
	"strings"
	"testing"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
)

type stubService struct{ job domain.Job }

func (s *stubService) Defaults() domain.Params { return domain.Params{Name: "default"} }
func (s *stubService) Submit(p domain.Params) (domain.Job, error) {
	s.job = domain.Job{ID: "first", Params: p, Status: "done"}
	return s.job, nil
}
func (s *stubService) List() []domain.Job { return []domain.Job{s.job} }

func TestModes(t *testing.T) {
	for _, tc := range []struct {
		args []string
		want Mode
	}{
		{nil, Web}, {[]string{"run", "--help"}, Run}, {[]string{"--version"}, Version}, {[]string{"version"}, Version},
	} {
		cmd, err := Parse(tc.args)
		if err != nil || cmd.Mode != tc.want {
			t.Fatal(tc.args, cmd, err)
		}
	}
	if _, err := Parse([]string{"unknown"}); err == nil {
		t.Fatal("accepted unknown command")
	}
}

func TestFilmRun(t *testing.T) {
	svc := new(stubService)
	cmd, err := Parse([]string{"run", "--model", "V2.1", "--km", "2e-5"})
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Run(t.Context(), svc, "results", io.Discard, io.Discard); err != nil {
		t.Fatal(err)
	}
	p := svc.job.Params
	if p.ModelVersion != "V2.1" || len(p.Km) != 1 || p.Km[0] != 2e-5 {
		t.Fatal(p)
	}
}

func TestRun(t *testing.T) {
	var out, diagnostics bytes.Buffer
	svc := new(stubService)
	cmd, err := Parse([]string{"run", "--temperature-c", "340", "--y-h2", "0.88", "--output-points", "101"})
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Run(t.Context(), svc, "results", &out, &diagnostics); err != nil {
		t.Fatal(err)
	}
	p := svc.job.Params
	if p.Name != "default" || p.Points != 101 || p.TemperatureC != 340 || math.Abs(p.C16-0.12) > 1e-12 {
		t.Fatal(p)
	}
	if out.String() != filepath.Join("results", "first")+"\n" || !strings.Contains(diagnostics.String(), "Demo") {
		t.Fatal(out.String(), diagnostics.String())
	}
}

func TestNoCalculationForHelpOrBadFlags(t *testing.T) {
	for _, args := range [][]string{{"--help"}, {"--output-points", "1"}, {"--output-points", "5", "--output-interval", "1"}, {"--bad"}} {
		var diagnostics bytes.Buffer
		svc := new(stubService)
		cmd, err := Parse(append([]string{"run"}, args...))
		if err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithCancel(t.Context())
		cancel()
		err = cmd.Run(ctx, svc, "results", io.Discard, &diagnostics)
		if args[0] == "--help" {
			if err != nil || !strings.Contains(diagnostics.String(), "temperature-c") {
				t.Fatal(err, diagnostics.String())
			}
		} else if err == nil {
			t.Fatal(args)
		}
		if svc.job.ID != "" {
			t.Fatal("unexpected calculation")
		}
	}
}
