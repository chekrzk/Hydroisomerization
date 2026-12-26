package domain

import (
	"fmt"
	"math"
	"regexp"
)

type Params struct {
	Name                                                      string
	TemperatureC, PressureMPa, RadiusMM, Porosity, Tortuosity float64
	H2, C16                                                   float64
	Cells                                                     int
	End, Interval, MaxStep                                    float64
	Points                                                    int
	Diffusion                                                 string
}

type Job struct {
	AppVersion string `json:",omitempty"`
	ID         string
	Status     string
	Error      string
	Params     Params
}

var validName = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

func (p *Params) Validate(start float64) error {
	if !validName.MatchString(p.Name) {
		return fmt.Errorf("имя расчёта: 1–64 символа A-Z, a-z, 0-9, точка, дефис или подчёркивание")
	}
	if p.Diffusion != "liquid_molecular" && p.Diffusion != "knudsen" {
		return fmt.Errorf("неизвестная модель диффузии")
	}
	if p.Points != 0 {
		if p.Points < 2 {
			return fmt.Errorf("нужно минимум две точки")
		}
		p.Interval = (p.End - start) / float64(p.Points-1)
	}
	for _, v := range []float64{p.TemperatureC + 273.15, p.PressureMPa * 1e6, p.RadiusMM / 1000, p.Porosity, p.Tortuosity, p.C16, p.End - start, p.Interval, p.MaxStep} {
		if v <= 0 || math.IsNaN(v) || math.IsInf(v, 0) {
			return fmt.Errorf("физические параметры и интервалы должны быть положительными")
		}
	}
	if p.Porosity >= 1 || !(p.H2 >= 0 && p.H2 < 1) || math.Abs(p.C16+p.H2-1) > 1e-10 {
		return fmt.Errorf("проверьте пористость и состав: сумма долей C16 и H₂ должна равняться 1")
	}
	// The dense Jacobian costs O((15N)^2). Bound local memory and output size.
	if p.Cells < 2 || p.Cells > 500 || math.Ceil((p.End-start)/p.Interval) > 50000 ||
		(math.Ceil((p.End-start)/p.Interval)+1)*float64(p.Cells) > 2000000 {
		return fmt.Errorf("лимиты локального режима: 2–500 ячеек, 50 000 интервалов, 2 млн строк профиля")
	}
	return nil
}
