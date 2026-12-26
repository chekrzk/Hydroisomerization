// Command dev rebuilds the local web UI. Run from local with go run ./cmd/dev.
package main

import (
	"context"
	"fmt"
	"io"
	"io/fs"
	"log"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
)

// Use mtime and size so embedded Plotly does not need to be re-read every tick.
func snapshot() (string, error) {
	var b strings.Builder
	for _, root := range []string{"cmd/api", "internal", "go.mod", "go.sum", "../config.yaml"} {
		err := filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if d.IsDir() || strings.HasSuffix(path, "_templ.go") || strings.HasSuffix(path, "_test.go") {
				return nil
			}
			info, err := d.Info()
			if err != nil {
				return err
			}
			fmt.Fprintf(&b, "%s %d %d\n", path, info.Size(), info.ModTime().UnixNano())
			return nil
		})
		if err != nil {
			return "", err
		}
	}
	return b.String(), nil
}

func run(ctx context.Context, name string, args ...string) error {
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("%s: %w", name, err)
	}
	return nil
}

type server struct {
	cmd   *exec.Cmd
	input io.WriteCloser
	done  chan error
}

func start(path string) (*server, error) {
	cmd := exec.Command(path)
	cmd.Env = append(os.Environ(), "HYDRO_MODE=dev", "HYDRO_DEV_PIPE=1")
	cmd.Stdout, cmd.Stderr = os.Stdout, os.Stderr
	pipe, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	if err = cmd.Start(); err != nil {
		pipe.Close()
		return nil, err
	}
	s := &server{cmd: cmd, input: pipe, done: make(chan error, 1)}
	go func() { s.done <- cmd.Wait() }()
	return s, nil
}

func (s *server) stop() {
	if s == nil {
		return
	}
	s.input.Close()
	select {
	case <-s.done:
	case <-time.After(10 * time.Second):
		s.cmd.Process.Kill()
		<-s.done
	}
}

func watch(ctx context.Context) error {
	tmp, err := os.MkdirTemp("", "hydroiso-watch-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(tmp)
	suffix := ""
	if runtime.GOOS == "windows" {
		suffix = ".exe"
	}
	// Keep the generator local to this project, independently of PATH.
	tool, err := filepath.Abs("bin/templ-v0.3.1118")
	if err != nil {
		return err
	}
	generator := filepath.Join(tool, "templ"+suffix)
	if _, err = os.Stat(generator); os.IsNotExist(err) {
		log.Print("Preparing templ v0.3.1118")
		install := exec.CommandContext(ctx, "go", "install", "github.com/a-h/templ/cmd/templ@v0.3.1118")
		install.Env = append(os.Environ(), "GOBIN="+tool)
		install.Stdout, install.Stderr = os.Stdout, os.Stderr
		if err = install.Run(); err != nil {
			return err
		}
	}
	var current *server
	defer func() { current.stop() }()
	ticker := time.NewTicker(400 * time.Millisecond)
	defer ticker.Stop()
	var previous string
	var exited <-chan error
	slot := 0
	for {
		select {
		case <-ctx.Done():
			return nil
		case err := <-exited:
			current = nil
			exited = nil
			if err == nil || ctx.Err() != nil {
				return nil
			}
			log.Printf("Server exited (%v). Waiting for changes.", err)
		case <-ticker.C:
			state, err := snapshot()
			if err != nil {
				log.Print(err)
				continue
			}
			if state == previous {
				continue
			}
			previous = state
			log.Print("Generating templates and compiling Hydroiso")
			if err = run(ctx, generator, "generate", "-path", "internal"); err != nil {
				log.Print(err)
				continue
			}
			path := filepath.Join(tmp, fmt.Sprintf("dev-%d%s", slot, suffix))
			if err = run(ctx, "go", "build", "-o", path, "./cmd/api"); err != nil {
				log.Print(err)
				continue
			}
			if ctx.Err() != nil {
				return nil
			}
			current.stop()
			current, err = start(path)
			if err != nil {
				return err
			}
			exited = current.done
			slot = 1 - slot
			log.Print("Dev build ready. Refresh the browser after the server starts.")
		}
	}
}

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	if err := watch(ctx); err != nil && ctx.Err() == nil {
		log.Fatal(err)
	}
}
