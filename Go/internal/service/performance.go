package service

import (
	"bytes"
	"encoding/csv"
	"errors"
	"io"
	"math"
	"strconv"
	"strings"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
)

type memoryCSV struct{ *bytes.Reader }

func (memoryCSV) Close() error { return nil }

// Older histories have no integral from CVODE. Reconstruct in memory so
// opening a historical run never modifies the data or launches a solver.
func (s *Service) legacyPerformance(job domain.Job) (io.ReadSeekCloser, error) {
	var inputs [3]*csv.Reader
	for i, name := range []string{"average_sources.csv", "surface_fluxes.csv", "averages.csv"} {
		f, err := s.repo.Open(job.ID, name)
		if err != nil {
			return nil, err
		}
		defer f.Close()
		inputs[i] = csv.NewReader(f)
	}
	var buf bytes.Buffer
	if err := reconstructPerformance(&buf, inputs, job.Params.RadiusMM/1000); err != nil {
		return nil, err
	}
	return memoryCSV{bytes.NewReader(buf.Bytes())}, nil
}

var errHistory = errors.New("inconsistent time series in archived simulation")

func reconstructPerformance(w io.Writer, inputs [3]*csv.Reader, radius float64) error {
	for i, rd := range inputs {
		head, err := rd.Read()
		if err != nil || len(head) < 2 || head[0] != "time_s" || head[1] != "n-C16H34" {
			return errHistory
		}
		if i == 1 && (len(head) < 4 || head[2] != "mono-iso-C16H34" || head[3] != "multi-iso-C16H34") {
			return errHistory
		}
	}
	out := csv.NewWriter(w)
	if err := out.Write([]string{"time_s", "c16_consumption_mol_m3_s", "c16_consumed_mol_m3", "isomer_flux_mol_m2_s", "integration_method"}); err != nil {
		return err
	}
	fmtNum := func(v float64) string { return strconv.FormatFloat(v, 'g', -1, 64) }
	var firstC, prevT, prevFlux, prevRate, supply, quantity float64
	method := "balance_trapezoid"
	if radius <= 0 {
		method = "rate_trapezoid"
	}
	widths := [3]int{2, 4, 2}
	for n := 0; ; n++ {
		var vals [3][4]float64
		eof := 0
		for i, rd := range inputs {
			row, err := rd.Read()
			if err == io.EOF {
				eof++
				continue
			}
			if err != nil {
				return err
			}
			for k, raw := range row[:widths[i]] {
				x, err := strconv.ParseFloat(strings.TrimSpace(raw), 64)
				if err != nil || math.IsNaN(x) || math.IsInf(x, 0) {
					return errHistory
				}
				vals[i][k] = x
			}
		}
		if eof == 3 && n > 0 {
			break
		}
		t, rate, flux, c := vals[0][0], -vals[0][1], vals[1][1], vals[2][1]
		if eof > 0 || t != vals[1][0] || t != vals[2][0] || n > 0 && t <= prevT {
			return errHistory
		}
		if n == 0 {
			firstC = c
		} else if radius > 0 {
			// Outward flux is positive. Lateral area per unit volume is 2/R.
			supply -= (t - prevT) * (prevFlux + flux) / radius
			quantity = firstC - c + supply
		} else {
			// Legacy Python jobs sometimes lack pellet geometry.
			quantity += (t - prevT) * (prevRate + rate) / 2
		}
		if err := out.Write([]string{fmtNum(t), fmtNum(rate), fmtNum(quantity), fmtNum(vals[1][2] + vals[1][3]), method}); err != nil {
			return err
		}
		prevT, prevFlux, prevRate = t, flux, rate
	}
	out.Flush()
	return out.Error()
}
