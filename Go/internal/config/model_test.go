package config

import (
	"fmt"

	"path/filepath"
	"strings"
	"testing"
)

func TestModelDefaults(t *testing.T) {
	m, err := LoadModel(filepath.Join("..", "..", "..", "config.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	p := m.Defaults()
	if p.TemperatureC != 320 || p.PressureMPa != 3 || p.RadiusMM != 1.5 || p.Cells != 100 {
		t.Fatal(p)
	}
	if _, err = m.ViscosityAt(773.15); err == nil {
		t.Fatal("accepted out of range liquid temperature")
	}
}

func TestInvalidEnv(t *testing.T) {
	for _, key := range []string{"PORT", "WORKERS", "OPEN_BROWSER"} {
		t.Run(key, func(t *testing.T) {
			t.Setenv("HYDRO_ENV_FILE", "")
			t.Setenv("HYDRO_PORT", "0")
			t.Setenv("HYDRO_OPEN_BROWSER", "false")
			t.Setenv("HYDRO_WORKERS", "1")
			t.Setenv("HYDRO_"+key, "wrong")
			if _, err := Load(); err == nil || !strings.Contains(fmt.Sprint(err), key) {
				t.Fatal(err)
			}
		})
	}
}
