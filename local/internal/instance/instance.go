// Package instance serializes web launches for one local profile.
// The OS releases the lock even after a crash. A stale port is never trusted.
package instance

import (
	"context"
	"crypto/rand"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Instance struct {
	file       *os.File
	listener   net.Listener
	url, token string
}

func (i *Instance) Close() {
	if i.listener != nil {
		i.listener.Close()
	}
	if i.file != nil {
		i.file.Close()
	}
}
func (i *Instance) Listener() net.Listener { return i.listener }
func (i *Instance) URL() string            { return i.url }
func (i *Instance) Token() string          { return i.token }

// Acquire returns a listener for the first process, or the checked URL for a second launch.
func Acquire(ctx context.Context, home, mode string, port int) (*Instance, error) {
	if err := os.MkdirAll(home, 0700); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(filepath.Join(home, mode+".lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	owner := false
	defer func() {
		if !owner {
			f.Close()
		}
	}()
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	for {
		ok, err := tryLock(f)
		if err != nil {
			return nil, err
		}
		if ok {
			l, err := net.Listen("tcp4", fmt.Sprintf("127.0.0.1:%d", port))
			if err != nil {
				return nil, fmt.Errorf("cannot start Hydroiso on port %d, check HYDRO_PORT: %w", port, err)
			}
			token := rand.Text()
			// Byte zero is locked on Windows. The remaining bytes can be read by a second process.
			if _, err = f.WriteAt([]byte(fmt.Sprintf("%d %s\n", l.Addr().(*net.TCPAddr).Port, token)), 1); err != nil {
				l.Close()
				return nil, err
			}
			owner = true
			return &Instance{file: f, listener: l, url: "http://" + l.Addr().String(), token: token}, nil
		}
		if url := existing(ctx, f); url != "" {
			return &Instance{url: url}, nil
		}
		select {
		case <-ctx.Done():
			return nil, fmt.Errorf("another Hydroiso instance is not responding: %w", ctx.Err())
		case <-time.After(100 * time.Millisecond):
		}
	}
}

func existing(ctx context.Context, f *os.File) string {
	var b [96]byte
	n, _ := f.ReadAt(b[:], 1)
	line, _, ok := strings.Cut(string(b[:n]), "\n")
	fields := strings.Fields(line)
	if !ok || len(fields) != 2 {
		return ""
	}
	port, err := strconv.Atoi(fields[0])
	if err != nil || port < 1 || port > 65535 {
		return ""
	}
	url := fmt.Sprintf("http://127.0.0.1:%d", port)
	c := http.Client{
		Timeout:       400 * time.Millisecond,
		Transport:     &http.Transport{DisableKeepAlives: true},
		CheckRedirect: func(*http.Request, []*http.Request) error { return errors.New("unexpected redirect") },
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url+"/api/version", nil)
	if err != nil {
		return ""
	}
	res, err := c.Do(req)
	if err != nil {
		return ""
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK || res.Header.Get("X-Hydroiso-Instance") != fields[1] {
		return ""
	}
	return url
}
