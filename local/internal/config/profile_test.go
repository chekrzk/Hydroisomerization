package config

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestProfiles(t *testing.T) {
	for _, key := range []string{"HOME", "ENV_FILE", "PORT", "OPEN_BROWSER", "MODEL", "SOLVER", "RESULTS", "WORKERS", "LOG_LEVEL"} {
		key = "HYDRO_" + key
		t.Setenv(key, "")
		os.Unsetenv(key)
	}
	root := t.TempDir()
	dist := filepath.Join(root, "build", "Hydroiso")
	exe := "hydroiso_v1"
	if runtime.GOOS == "windows" {
		exe += ".exe"
	}
	for _, f := range []string{filepath.Join(root, "config.yaml"), filepath.Join(dist, "config.yaml"), filepath.Join(dist, "engine", exe)} {
		if err := os.MkdirAll(filepath.Dir(f), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(f, nil, 0600); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("HYDRO_MODE", "dev")
	dev, err := load(dist, filepath.Join(root, "local"), root)
	if err != nil || dev.Browser || dev.Port != 9993 || dev.Model != filepath.Join(root, "config.yaml") {
		t.Fatal(dev, err)
	}
	t.Setenv("HYDRO_MODE", "desktop")
	desktop, err := load(dist, root, root)
	if err != nil || !desktop.Browser || desktop.Port != 9992 || desktop.Results == dev.Results || desktop.Model == dev.Model || desktop.Solver != dev.Solver {
		t.Fatal(desktop, err)
	}
	if err = os.MkdirAll(desktop.Home, 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(desktop.Home, "settings.env"), []byte("HYDRO_PORT=4567\nHYDRO_WORKERS=2\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("HYDRO_PORT", "4568")
	cfg, err := load(dist, root, root)
	if err != nil || cfg.Port != 4568 || cfg.Workers != 2 {
		t.Fatal(cfg, err)
	}
}
