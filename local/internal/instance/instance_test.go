package instance

import (
	"context"
	"net"
	"net/http"
	"testing"
	"time"
)

func TestReuseAndRestart(t *testing.T) {
	home := t.TempDir()
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	first, err := Acquire(ctx, home, "dev", 0)
	if err != nil {
		t.Fatal(err)
	}
	defer first.Close()
	server := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/version" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("X-Hydroiso-Instance", first.Token())
	})}
	go server.Serve(first.Listener())
	defer server.Close()
	second, err := Acquire(ctx, home, "dev", 0)
	if err != nil {
		t.Fatal(err)
	}
	if second.Listener() != nil || second.URL() != first.URL() {
		t.Fatal("second server started")
	}
	other, err := Acquire(ctx, home, "desktop", 0)
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close()
	if other.Listener() == nil {
		t.Fatal("profiles should be independent")
	}
	first.Close()
	next, err := Acquire(ctx, home, "dev", 0)
	if err != nil {
		t.Fatal(err)
	}
	defer next.Close()
	if next.Listener() == nil || next.Token() == first.Token() {
		t.Fatal("lock was not reclaimed")
	}
}

func TestOccupiedPortIsNotHydroiso(t *testing.T) {
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	if inst, err := Acquire(context.Background(), t.TempDir(), "desktop", l.Addr().(*net.TCPAddr).Port); err == nil {
		inst.Close()
		t.Fatal("accepted foreign listener")
	}
}
