package config

import (
	"fmt"
	"math"
	"os"
	"sort"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
	"gopkg.in/yaml.v3"
)

type quantity struct {
	Value         float64
	Mode, Unit    string
	ReferenceUnit string `yaml:"reference_unit"`
}
type direction struct {
	Log    *quantity `yaml:"ln_k0"`
	Energy *quantity `yaml:"E"`
}
type reaction struct {
	Forward, Reverse *direction
	Reversible       bool
}
type viscosity struct {
	T  float64 `yaml:"temperature_K"`
	Mu float64 `yaml:"viscosity_Pa_s"`
}
type Model struct {
	External struct {
		Km []float64 `yaml:"km_m_s"`
	} `yaml:"external_transfer"`
	Version    string `yaml:"model_version"`
	Mode       string `yaml:"run_mode"`
	Name       string `yaml:"run_name"`
	Conditions struct{ Temperature, Pressure quantity }
	Pellet     struct {
		Radius, Porosity, Tortuosity quantity
		Micro                        quantity `yaml:"micropore_volume"`
		Meso                         quantity `yaml:"mesopore_volume"`
		Density                      quantity `yaml:"skeletal_density"`
		Area                         quantity `yaml:"bet_surface_area"`
		Pore                         quantity `yaml:"pore_radius"`
	}
	Bulk struct {
		Input     string             `yaml:"composition_input"`
		Fractions map[string]float64 `yaml:"mole_fractions"`
	}
	Initial struct {
		Model          string
		Concentrations map[string]quantity
	} `yaml:"initial_conditions"`
	Species map[string]struct {
		Mass quantity `yaml:"molar_mass"`
	}
	Kinetics struct {
		Acid      struct{ Activity quantity } `yaml:"acid_sites"`
		Embedding struct {
			Ref quantity `yaml:"normalization_concentration"`
		} `yaml:"demo_embedding"`
		Reactions map[string]reaction
	}
	Diffusion struct {
		Model     string
		Ref       quantity                    `yaml:"reference_temperature"`
		Viscosity struct{ Table []viscosity } `yaml:"solvent_viscosity"`
		D         map[string]quantity         `yaml:"reference_bulk_diffusivity"`
	}
	Numerics struct {
		Spatial struct {
			Cells int `yaml:"radial_cells"`
		}
		Time struct {
			Mode     string
			Start    quantity `yaml:"start_time"`
			End      quantity `yaml:"end_time"`
			Interval quantity `yaml:"output_interval"`
		}
		Solver struct {
			Backend, Method string
			Rtol            float64
			Atol            quantity
			Linear          string   `yaml:"linear_solver"`
			Step            quantity `yaml:"initial_step"`
			MaxStep         quantity `yaml:"max_step"`
			MaxSteps        int      `yaml:"max_steps"`
		}
	}
	Nonnegativity struct {
		Warn  quantity `yaml:"warning_tolerance"`
		Error quantity `yaml:"error_tolerance"`
	}
}

// Check physical units before deriving parameters from the YAML values.
func (m *Model) checkUnits() error {
	p, n := m.Pellet, m.Numerics
	groups := map[string][]quantity{
		"K":      {m.Conditions.Temperature, m.Diffusion.Ref},
		"Pa":     {m.Conditions.Pressure},
		"m":      {p.Radius, p.Pore},
		"1":      {p.Porosity, p.Tortuosity, m.Kinetics.Acid.Activity},
		"m^3/kg": {p.Micro, p.Meso}, "m^2/kg": {p.Area}, "kg/m^3": {p.Density},
		"s":       {n.Time.Start, n.Time.End, n.Time.Interval, n.Solver.Step, n.Solver.MaxStep},
		"mol/m^3": {n.Solver.Atol, m.Nonnegativity.Warn, m.Nonnegativity.Error},
	}
	for _, v := range m.Species {
		groups["kg/mol"] = append(groups["kg/mol"], v.Mass)
	}
	for _, v := range m.Diffusion.D {
		groups["m^2/s"] = append(groups["m^2/s"], v)
	}
	if m.Initial.Model == "user_defined" {
		for _, v := range m.Initial.Concentrations {
			groups["mol/m^3"] = append(groups["mol/m^3"], v)
		}
	}
	for expected, fields := range groups {
		for _, v := range fields {
			if v.Unit != expected {
				return fmt.Errorf("единица измерения %q в config.yaml, ожидается %q", v.Unit, expected)
			}
		}
	}
	return nil
}

func LoadModel(path string) (*Model, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	m := new(Model)
	if err = yaml.Unmarshal(data, m); err != nil {
		return nil, err
	}
	if err = m.checkUnits(); err != nil {
		return nil, err
	}
	if m.Numerics.Solver.Backend != "cvode" || m.Numerics.Solver.Method != "bdf" {
		return nil, fmt.Errorf("ожидается CVODE BDF")
	}
	if (m.Version != domain.V1 && m.Version != domain.V21) || m.Mode != "demo" || m.Numerics.Time.Mode != "transient" || m.Numerics.Solver.Linear != "dense" || m.Bulk.Input != "mole_fraction" || m.Kinetics.Embedding.Ref.Mode != "ideal_gas_total_at_bulk_conditions" {
		return nil, fmt.Errorf("ожидается V1 или V2.1 demo, transient, dense, mole_fraction и нормировка P/(RT)")
	}
	if len(m.Species) != 15 || len(m.Kinetics.Reactions) != 15 {
		return nil, fmt.Errorf("ожидаются 15 веществ и 15 стадий")
	}
	for k, v := range m.Bulk.Fractions {
		if k != "C1" && k != "C4" && v != 0 {
			return nil, fmt.Errorf("в питании поддерживаются C1 и C4")
		}
	}
	p := &m.Pellet
	vol := p.Micro.Value + p.Meso.Value
	if p.Porosity.Mode == "from_skeletal_density_and_pore_volume" {
		p.Porosity.Value = vol / (vol + 1/p.Density.Value)
	}
	if p.Pore.Mode == "calculated_from_total_pore_volume_and_bet" {
		p.Pore.Value = 2 * vol / p.Area.Value
	}
	table := m.Diffusion.Viscosity.Table
	sort.Slice(table, func(i, j int) bool { return table[i].T < table[j].T })
	for i, row := range table {
		if !(row.Mu > 0 && row.T > 0) || i > 0 && row.T == table[i-1].T {
			return nil, fmt.Errorf("ошибка таблицы вязкости")
		}
	}
	return m, nil
}

func (m *Model) Defaults() domain.Params {
	n, p := m.Numerics, m.Pellet
	var km []float64
	if m.Version == domain.V21 {
		km = append(km, m.External.Km...)
	}
	return domain.Params{
		ModelVersion: m.Version,
		Km:           km,
		Name:         m.Name,
		TemperatureC: m.Conditions.Temperature.Value - 273.15,
		PressureMPa:  m.Conditions.Pressure.Value / 1e6,
		RadiusMM:     p.Radius.Value * 1000,
		Porosity:     p.Porosity.Value,
		Tortuosity:   p.Tortuosity.Value,
		H2:           m.Bulk.Fractions["C4"],
		C16:          m.Bulk.Fractions["C1"],
		Cells:        n.Spatial.Cells,
		End:          n.Time.End.Value,
		Interval:     n.Time.Interval.Value,
		MaxStep:      n.Solver.MaxStep.Value,
		Diffusion:    m.Diffusion.Model,
	}
}

// ViscosityAt interpolates log(viscosity) in the tabulated temperature range.
func (m *Model) ViscosityAt(t float64) (float64, error) {
	a := m.Diffusion.Viscosity.Table
	for i := 1; i < len(a); i++ {
		l, r := a[i-1], a[i]
		if t >= l.T && t <= r.T {
			f := (t - l.T) / (r.T - l.T)
			return math.Exp(math.Log(l.Mu) + f*(math.Log(r.Mu)-math.Log(l.Mu))), nil
		}
	}
	return 0, fmt.Errorf("температура %g К вне таблицы вязкости", t)
}

// Arrhenius returns ln(A) for A in 1/min and activation energy in J/mol.
func (d *direction) Arrhenius() (float64, float64, error) {
	if d == nil || d.Energy == nil || d.Log == nil {
		return 0, 0, fmt.Errorf("отсутствуют параметры Аррениуса")
	}
	factor := map[string]float64{"J/mol": 1, "kJ/mol": 1000, "kcal/mol": 4184}[d.Energy.Unit]
	if factor == 0 {
		return 0, 0, fmt.Errorf("некорректная единица энергии %q", d.Energy.Unit)
	}
	if d.Log.ReferenceUnit != "1/min" {
		return 0, 0, fmt.Errorf("для ln_k0 ожидается reference_unit 1/min")
	}
	return d.Log.Value, d.Energy.Value * factor, nil
}
