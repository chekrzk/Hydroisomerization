package domain

import (
	"fmt"
	"math"
	"regexp"
)

const (
	V1         = "V1"
	V21        = "V2.1"
	Components = 15
)

type Params struct {
	ModelVersion                                              string
	Km                                                        []float64 `json:",omitempty"` // m/s, one common value or C1..C15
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
	switch p.ModelVersion {
	case "", V1:
		p.ModelVersion = V1
		if p.Km != nil {
			return fmt.Errorf("коэффициенты kₘ доступны только в V2.1")
		}
	case V21:
		if len(p.Km) != 1 && len(p.Km) != Components {
			return fmt.Errorf("V2.1 требует один kₘ или 15 значений для C1–C15, м/с")
		}
		for i, k := range p.Km {
			if !(k > 0) || math.IsInf(k, 0) {
				return fmt.Errorf("kₘ для C%d должен быть положительным и конечным, м/с", i+1)
			}
		}
	default:
		return fmt.Errorf("ожидается версия модели V1 или V2.1")
	}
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
