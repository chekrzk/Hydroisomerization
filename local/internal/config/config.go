package config

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strconv"

	"github.com/joho/godotenv"
)

// build.ps1 sets the desktop profile. Plain go run uses development defaults.
var defaultMode = "dev"

type Config struct {
	Mode                                   string
	Home, Solver, Results, Model, LogLevel string
	Port, Workers                          int
	Browser                                bool
}

func Load() (Config, error) {
	var c Config
	exe, err := os.Executable()
	if err != nil {
		return c, err
	}
	cwd, err := os.Getwd()
	if err != nil {
		return c, err
	}
	local, err := os.UserCacheDir()
	if err != nil {
		return c, err
	}
	return load(filepath.Dir(exe), cwd, local)
}

func load(root, cwd, local string) (Config, error) {
	var c Config
	c.Mode = defaultMode
	if mode, ok := os.LookupEnv("HYDRO_MODE"); ok {
		c.Mode = mode
	}
	var home, port, browser, level string
	var binary string
	switch c.Mode {
	case "desktop":
		home = filepath.Join(local, "Hydroiso")
		port, browser, level = "9992", "true", "info"
		binary = filepath.Join(root, "engine")
	case "dev":
		home = filepath.Join(local, "Hydroiso-dev")
		port, browser, level = "9993", "false", "debug"
		root = cwd
		if _, e := os.Stat(filepath.Join(root, "config.yaml")); os.IsNotExist(e) {
			root = filepath.Dir(cwd)
		}
		binary = filepath.Join(root, "build", "Hydroiso", "engine")
	default:
		return c, fmt.Errorf("invalid HYDRO_MODE (dev or desktop)")
	}
	if h, ok := os.LookupEnv("HYDRO_HOME"); ok {
		home = h
	}

	// Only read a file in the user's profile or a path they selected explicitly.
	path, explicit := os.LookupEnv("HYDRO_ENV_FILE")
	if !explicit {
		path = filepath.Join(home, "settings.env")
	}
	var settings map[string]string
	if path != "" {
		var err error
		settings, err = godotenv.Read(path)
		if err != nil && (explicit || !errors.Is(err, os.ErrNotExist)) {
			return c, err
		}
	}
	get := func(key, def string) string {
		name := "HYDRO_" + key
		if value, ok := os.LookupEnv(name); ok {
			return value
		}
		if value, ok := settings[name]; ok {
			return value
		}
		return def
	}
	c.Home = get("HOME", home)
	c.Model = get("MODEL", filepath.Join(root, "config.yaml"))
	c.Results = get("RESULTS", filepath.Join(c.Home, "results"))
	name := "hydroiso_v1"
	if runtime.GOOS == "windows" {
		name += ".exe"
	}
	c.Solver = get("SOLVER", filepath.Join(binary, name))
	c.LogLevel = get("LOG_LEVEL", level)
	var err error
	if c.Port, err = strconv.Atoi(get("PORT", port)); err != nil || c.Port < 0 || c.Port > 65535 {
		return c, fmt.Errorf("invalid HYDRO_PORT")
	}
	if c.Workers, err = strconv.Atoi(get("WORKERS", "1")); err != nil || c.Workers < 1 || c.Workers > 16 {
		return c, fmt.Errorf("invalid HYDRO_WORKERS (1..16)")
	}
	if c.Browser, err = strconv.ParseBool(get("OPEN_BROWSER", browser)); err != nil {
		return c, fmt.Errorf("invalid HYDRO_OPEN_BROWSER")
	}
	for _, p := range []*string{&c.Home, &c.Model, &c.Results, &c.Solver} {
		if *p == "" {
			return c, fmt.Errorf("empty local path")
		}
		*p, err = filepath.Abs(*p)
		if err != nil {
			return c, err
		}
	}
	for _, p := range []string{c.Solver, c.Model} {
		fi, e := os.Stat(p)
		if e != nil {
			return c, fmt.Errorf("check HYDRO_SOLVER / HYDRO_MODEL and run local/build.ps1 for development: %w", e)
		}
		if !fi.Mode().IsRegular() {
			return c, fmt.Errorf("expected file: %s", p)
		}
	}
	return c, nil
}
