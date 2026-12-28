package fortran

import (
	"bytes"
	"fmt"
	"strconv"
	"strings"

	"github.com/chekrzk/Hydroisomerization/Go/internal/config"
	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
)

const inputFile = "fortran_config.nml"

func number(v float64) string { return strconv.FormatFloat(v, 'g', -1, 64) }

// namelist resolves coupled parameters and serializes the solver input in SI.
func namelist(m *config.Model, p domain.Params) (domain.Params, []byte, error) {
	start := m.Numerics.Time.Start.Value
	fail := func(err error) (domain.Params, []byte, error) { return p, nil, err }
	if err := p.Validate(start); err != nil {
		return fail(err)
	}
	t, pressure := p.TemperatureC+273.15, p.PressureMPa*1e6
	ref := pressure / (8.314462618 * t)
	d := m.Diffusion
	mu, mu0 := 1., 1.
	if p.Diffusion == "liquid_molecular" {
		var err error
		if mu, err = m.ViscosityAt(t); err != nil {
			return fail(err)
		}
		if mu0, err = m.ViscosityAt(d.Ref.Value); err != nil {
			return fail(err)
		}
	}
	var buf bytes.Buffer
	fmt.Fprintf(&buf, "&simulation\n run_mode = 'demo'\n run_name = '%s'\n simulation_mode = 'transient'\n diffusion_model = '%s'\n", p.Name, p.Diffusion)
	numericStart := buf.Len()
	put := func(k string, v any) { fmt.Fprintf(&buf, " %s = %v\n", k, v) }
	s := m.Numerics.Solver
	if !(m.Pellet.Pore.Value > 0 && s.Rtol > 0 && s.Atol.Value > 0 && s.Step.Value > 0 && s.MaxSteps > 0 && ref > 0 && m.Nonnegativity.Error.Value > 0) {
		return fail(fmt.Errorf("некорректные параметры гранулы или решателя"))
	}
	// Omit both keys for V1 so legacy namelist readers still work.
	if p.ModelVersion == domain.V21 {
		put("model_version", "'V2.1'")
		values := make([]string, domain.Components)
		for i := range values {
			values[i] = number(p.Km[0])
			if len(p.Km) == domain.Components {
				values[i] = number(p.Km[i])
			}
		}
		put("km", strings.Join(values, ", "))
	}
	put("temperature", t)
	put("pressure", pressure)
	put("nr", p.Cells)
	put("radius", p.RadiusMM/1000)
	put("porosity", p.Porosity)
	put("tortuosity", p.Tortuosity)
	put("pore_radius", m.Pellet.Pore.Value)
	put("diffusivity_reference_temperature", d.Ref.Value)
	put("solvent_viscosity_reference", mu0)
	put("solvent_viscosity", mu)
	put("acid_activity", m.Kinetics.Acid.Activity.Value)
	put("concentration_reference", ref)
	put("t_start", start)
	put("t_end", p.End)
	put("output_interval", p.Interval)
	put("max_step", p.MaxStep)
	put("rtol", s.Rtol)
	put("atol", s.Atol.Value)
	put("initial_step", s.Step.Value)
	put("max_steps", s.MaxSteps)
	put("negative_warning", m.Nonnegativity.Warn.Value)
	put("negative_error", m.Nonnegativity.Error.Value)
	fields := []string{"molar_mass", "bulk_diffusivity_reference", "c_bulk", "c_initial", "ln_k0_forward", "activation_forward", "ln_k0_reverse", "activation_reverse", "reversible"}
	arr := make([][]string, len(fields))
	for i := 1; i <= 15; i++ {
		c := fmt.Sprintf("C%d", i)
		r := m.Kinetics.Reactions[fmt.Sprintf("R%d", i)]
		mass, db := m.Species[c].Mass.Value, d.D[c].Value
		if !(mass > 0) || p.Diffusion == "liquid_molecular" && !(db > 0) {
			return fail(fmt.Errorf("нет массы или диффузии для %s", c))
		}
		if r.Reversible != (r.Reverse != nil) || i == 15 && r.Reversible {
			return fail(fmt.Errorf("некорректная обратимость R%d", i))
		}
		lf, ef, err := r.Forward.Arrhenius()
		if err != nil {
			return fail(err)
		}
		lr, er := 0., 0.
		rev := ".false."
		if r.Reversible {
			lr, er, err = r.Reverse.Arrhenius()
			if err != nil {
				return fail(err)
			}
			rev = ".true."
		}
		bulk := 0.
		if i == 1 {
			bulk = p.C16 * ref
		} else if i == 4 {
			bulk = p.H2 * ref
		}
		initial := bulk
		switch m.Initial.Model {
		case "bulk_equilibrated":
		case "hydrogen_pretreated":
			if i != 4 {
				initial = 0
			}
		case "user_defined":
			v, ok := m.Initial.Concentrations[c]
			if !ok || v.Value < 0 {
				return fail(fmt.Errorf("нет начальной концентрации %s", c))
			}
			initial = v.Value
		default:
			return fail(fmt.Errorf("неизвестная начальная модель"))
		}
		for j, v := range []float64{mass, db, bulk, initial, lf, ef, lr, er} {
			arr[j] = append(arr[j], number(v))
		}
		arr[8] = append(arr[8], rev)
	}
	for j, k := range fields {
		put(k, strings.Join(arr[j], ", "))
	}
	buf.WriteString("/\n")
	if bytes.Contains(buf.Bytes()[numericStart:], []byte("NaN")) || bytes.Contains(buf.Bytes()[numericStart:], []byte("Inf")) {
		return fail(fmt.Errorf("нечисловой параметр"))
	}
	return p, buf.Bytes(), nil
}
