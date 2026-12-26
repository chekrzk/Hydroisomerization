package app

import (
	"context"
	"fmt"
	"io"
	"os"
	"os/signal"
	"syscall"

	"github.com/rs/zerolog"

	"github.com/chekrzk/Hydroisomerization/local/internal/config"
	"github.com/chekrzk/Hydroisomerization/local/internal/infra/fortran"
	"github.com/chekrzk/Hydroisomerization/local/internal/infra/repository"
	"github.com/chekrzk/Hydroisomerization/local/internal/instance"
	"github.com/chekrzk/Hydroisomerization/local/internal/logging"
	"github.com/chekrzk/Hydroisomerization/local/internal/service"
	"github.com/chekrzk/Hydroisomerization/local/internal/transport/cli"
	httptransport "github.com/chekrzk/Hydroisomerization/local/internal/transport/http"
	"github.com/chekrzk/Hydroisomerization/local/internal/version"
)

func Run() error {
	command, err := cli.Parse(os.Args[1:])
	if err != nil {
		return err
	}
	if command.Mode == cli.Version {
		return cli.PrintVersion(os.Stdout)
	}
	web := command.Mode == cli.Web
	cfg, err := config.Load()
	if err != nil {
		return err
	}
	var console io.Writer
	if web {
		console = os.Stderr
	}
	log, closer, err := logging.New(cfg.Home, cfg.LogLevel, console)
	if err != nil {
		return err
	}
	defer closer.Close()
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if web && cfg.Mode == "dev" && os.Getenv("HYDRO_DEV_PIPE") == "1" {
		// The development watcher closes stdin to ask for a graceful restart.
		go func() { io.Copy(io.Discard, os.Stdin); cancel() }()
	}
	if err = launch(ctx, cfg, log, command); err != nil {
		log.Error().Err(err).Msg("Hydroiso stopped")
		return err
	}
	return nil
}

func launch(ctx context.Context, c config.Config, log zerolog.Logger, command cli.Command) error {
	web := command.Mode == cli.Web
	var inst *instance.Instance
	if web {
		var err error
		inst, err = instance.Acquire(ctx, c.Home, c.Mode, c.Port)
		if err != nil {
			return err
		}
		defer inst.Close()
		if inst.Listener() == nil {
			fmt.Println("Hydroiso already running", inst.URL())
			if c.Browser {
				openBrowser(inst.URL(), log)
			}
			return nil
		}
		log.Info().Str("version", version.Number).Str("mode", c.Mode).Msg("Starting Hydroiso")
		defer func() { log.Info().Msg("Stopped") }()
	}

	m, err := config.LoadModel(c.Model)
	if err != nil {
		return err
	}
	solver, err := fortran.New(c.Solver, m, log)
	if err != nil {
		return err
	}
	log.Info().Str("model", c.Model).Str("solver", c.Solver).Msg("Configuration loaded")
	r, err := repository.New(c.Results)
	if err != nil {
		return err
	}
	svc, err := service.New(r, solver, c.Workers, log)
	if err != nil {
		return err
	}
	defer svc.Close()
	if !web {
		return command.Run(ctx, svc, c.Results, os.Stdout, os.Stderr)
	}
	log.Info().Int("history", len(svc.List())).Int("workers", c.Workers).Str("dir", c.Results).Msg("Results loaded")
	fmt.Println("Hydroiso", inst.URL(), "  Ctrl+C — остановить")
	log.Info().Str("url", inst.URL()).Msg("HTTP server listening")
	server := httptransport.NewServer(svc, log)
	if c.Browser {
		openBrowser(inst.URL(), log)
	}
	return server.Run(ctx, inst.Listener(), inst.Token())
}
