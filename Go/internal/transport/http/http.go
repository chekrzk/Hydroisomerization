package http

import (
	"context"
	"embed"
	"encoding/json"
	"io"
	"mime"
	"net"
	"net/http"
	"time"

	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
	"github.com/chekrzk/Hydroisomerization/Go/internal/version"
	"github.com/rs/zerolog"
)

//go:embed static
var assets embed.FS

type Services interface {
	Defaults() domain.Params
	List() []domain.Job
	Submit(domain.Params) (domain.Job, error)
	Cancel(string) bool
	Open(string, string) (io.ReadSeekCloser, error)
}
type Server struct {
	mux     *http.ServeMux
	service Services
	log     zerolog.Logger
}

func NewServer(svc Services, log zerolog.Logger) *Server {
	s := &Server{http.NewServeMux(), svc, log.With().Str("component", "http").Logger()}
	s.RegisterRoutes()
	return s
}

func (s *Server) RegisterRoutes() {
	s.mux.Handle("GET /static/", http.FileServerFS(assets))
	s.mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		if err := Dashboard(s.service.Defaults(), s.service.List()).Render(r.Context(), w); err != nil {
			s.log.Error().Err(err).Msg("render")
		}
	})
	s.mux.HandleFunc("GET /api/runs", func(w http.ResponseWriter, r *http.Request) { respond(w, 200, s.service.List()) })
	s.mux.HandleFunc("GET /api/defaults", func(w http.ResponseWriter, r *http.Request) { respond(w, 200, s.service.Defaults()) })
	s.mux.HandleFunc("POST /api/runs", func(w http.ResponseWriter, r *http.Request) {
		if typ, _, err := mime.ParseMediaType(r.Header.Get("Content-Type")); err != nil || typ != "application/json" {
			http.Error(w, "application/json required", 415)
			return
		}
		defaults := s.service.Defaults()
		defaultKm := defaults.Km
		defaults.Km = nil
		p := &defaults
		d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192))
		d.DisallowUnknownFields()
		if err := d.Decode(&p); err != nil || p == nil || d.Decode(new(any)) != io.EOF {
			http.Error(w, "Некорректный JSON", 400)
			return
		}
		if p.ModelVersion == domain.V21 && p.Km == nil {
			p.Km = defaultKm
		}
		job, err := s.service.Submit(*p)
		if err != nil {
			http.Error(w, err.Error(), 422)
			return
		}
		respond(w, 202, job)
	})
	s.mux.HandleFunc("DELETE /api/runs/{id}", func(w http.ResponseWriter, r *http.Request) {
		if !s.service.Cancel(r.PathValue("id")) {
			http.NotFound(w, r)
			return
		}
		w.WriteHeader(202)
	})
	s.mux.HandleFunc("GET /api/runs/{id}/{file}", func(w http.ResponseWriter, r *http.Request) {
		name := r.PathValue("file")
		f, err := s.service.Open(r.PathValue("id"), name)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		defer f.Close()
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		if r.URL.Query().Has("download") {
			w.Header().Set("Content-Disposition", "attachment; filename="+name)
		}
		http.ServeContent(w, r, name, time.Time{}, f)
	})
}
func respond(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

func (s *Server) Handler(addr string) http.Handler {
	safe := http.NewCrossOriginProtection().Handler(s.mux)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != addr {
			http.Error(w, "Invalid host", 403)
			return
		}
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'")
		w.Header().Set("Cache-Control", "no-store")
		safe.ServeHTTP(w, r)
	})
}
func (s *Server) Run(ctx context.Context, l net.Listener, token string) error {
	s.mux.HandleFunc("GET /api/version", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Hydroiso-Instance", token)
		respond(w, http.StatusOK, map[string]string{"version": version.Number})
	})
	addr := l.Addr().String()
	srv := http.Server{Handler: s.Handler(addr), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second, IdleTimeout: 60 * time.Second}
	done := make(chan error, 1)
	go func() { done <- srv.Serve(l) }()
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		timeout, stop := context.WithTimeout(context.Background(), 5*time.Second)
		defer stop()
		return srv.Shutdown(timeout)
	}
}
