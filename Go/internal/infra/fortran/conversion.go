package fortran

import (
	"encoding/csv"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

// conversion derives the depletion series from the solver's volume averages.
func conversion(dir string) error {
	in, err := os.Open(filepath.Join(dir, "averages.csv"))
	if err != nil {
		return err
	}
	defer in.Close()
	rd := csv.NewReader(in)
	header, err := rd.Read()
	if err != nil || len(header) < 2 || header[1] != "n-C16H34" {
		return fmt.Errorf("invalid averages.csv")
	}
	out, err := os.Create(filepath.Join(dir, "conversion.csv"))
	if err != nil {
		return err
	}
	defer out.Close()
	w := csv.NewWriter(out)
	if err = w.Write([]string{"time_s", "conversion_C16"}); err != nil {
		return err
	}
	var initial float64
	for i := 0; ; i++ {
		row, err := rd.Read()
		if err == io.EOF && i > 0 {
			break
		}
		if err != nil {
			return err
		}
		c, err := strconv.ParseFloat(strings.TrimSpace(row[1]), 64)
		if err != nil || math.IsNaN(c) || math.IsInf(c, 0) {
			return fmt.Errorf("invalid concentration")
		}
		if i == 0 {
			initial = c
		}
		value := "" // Undefined for a hydrogen-pretreated grain.
		if initial > 0 {
			value = strconv.FormatFloat(1-c/initial, 'g', -1, 64)
		}
		if err = w.Write([]string{row[0], value}); err != nil {
			return err
		}
	}
	w.Flush()
	return w.Error()
}
