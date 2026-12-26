package fortran

import (
	"math"
	"path/filepath"
	"strings"
	"testing"

	"github.com/chekrzk/Hydroisomerization/local/internal/config"
)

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
