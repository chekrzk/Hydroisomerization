package fortran

import (
	"math"
	"path/filepath"
	"strings"
	"testing"

	"github.com/chekrzk/Hydroisomerization/Go/internal/config"
)

func TestFilmNamelist(t *testing.T) {
	m, err := config.LoadModel(filepath.Join("..", "..", "..", "..", "config.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	m.Version = "V1"
	p := m.Defaults()
	_, raw, err := namelist(m, p)
	if err != nil || strings.Contains(string(raw), "km =") || strings.Contains(string(raw), "model_version") {
		t.Fatal("V1 compatibility", err)
	}
	p.ModelVersion = "V2.1"
	for _, bad := range [][]float64{nil, {}, {0}, {-1}, {1, 2}, {math.NaN()}, {math.Inf(1)}} {
		p.Km = bad
		if _, _, err = namelist(m, p); err == nil {
			t.Fatal("invalid km", bad)
		}
	}
	p.Km = []float64{1e-5}
	_, raw, err = namelist(m, p)
	if err != nil || !strings.Contains(string(raw), "model_version = 'V2.1'") || !strings.Contains(string(raw), "km = "+strings.Repeat("1e-05, ", 14)+"1e-05\n") {
		t.Fatal(string(raw), err)
	}
	m.Version = "V2.1"
	m.External.Km = make([]float64, 15)
	for i := range m.External.Km {
		m.External.Km[i] = float64(i + 1)
	}
	_, raw, err = namelist(m, m.Defaults())
	if err != nil || !strings.Contains(string(raw), "km = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15\n") {
		t.Fatal(string(raw), err)
	}
}

func TestNamelist(t *testing.T) {
	m, err := config.LoadModel(filepath.Join("..", "..", "..", "..", "config.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	p := m.Defaults()
	p.Points = 721
	effective, raw, err := namelist(m, p)
	if err != nil {
		t.Fatal(err)
	}
	if effective.Interval != 5 {
		t.Fatal(effective)
	}
	for _, part := range []string{"nr = 100", "temperature = 593.15", "activation_forward = 218404.8", "pressure = 3e+06", "radius = 0.0015", "c_bulk = 42.58146", "solvent_viscosity = 0.00016652"} {
		if !strings.Contains(string(raw), part) {
			t.Errorf("missing %s", part)
		}
	}
	p.TemperatureC = 340
	_, next, err := namelist(m, p)
	if err != nil || strings.Contains(string(next), "c_bulk = 42.58146") {
		t.Fatal("normalization not updated", err)
	}
	p.TemperatureC = 500
	if _, _, err = namelist(m, p); err == nil {
		t.Fatal("accepted out of range liquid temperature")
	}
	p = m.Defaults()
	p.H2 = 0.1
	if _, _, err = namelist(m, p); err == nil {
		t.Fatal("accepted incorrect feed")
	}
	p = m.Defaults()
	p.End = math.NaN()
	if _, _, err = namelist(m, p); err == nil {
		t.Fatal("accepted NaN")
	}
}
