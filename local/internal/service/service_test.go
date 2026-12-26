package service

import (
	"context"
	"errors"
	"io"
	"io/fs"
	"testing"
	"time"

	"github.com/chekrzk/Hydroisomerization/local/internal/domain"
	"github.com/rs/zerolog"
)

type fakeEngine struct{ started chan string }

func (e fakeEngine) Defaults() domain.Params { return domain.Params{Name: "default"} }
func (e fakeEngine) Prepare(p domain.Params) (Simulation, error) {
	if p.Name == "" {
		return Simulation{}, errors.New("missing name")
	}
	p.Interval = 5
	return Simulation{Params: p, Run: func(ctx context.Context, dir string) error {
		e.started <- dir
		<-ctx.Done()
		return ctx.Err()
	}}, nil
}

type fakeRepo struct{}

func (fakeRepo) History() ([]domain.Job, error)                     { return nil, nil }
func (fakeRepo) Prepare(id string, p domain.Params) (string, error) { return id, nil }
func (fakeRepo) Open(id, name string) (io.ReadSeekCloser, error)    { return nil, fs.ErrNotExist }
func (fakeRepo) Finish(j domain.Job) error                          { return errors.New("cancelled job was published") }

func TestQueueCancellation(t *testing.T) {
	e := fakeEngine{started: make(chan string, 2)}
	s, err := New(fakeRepo{}, e, 1, zerolog.Nop())
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	if _, err = s.Submit(domain.Params{}); err == nil || len(s.List()) != 0 {
		t.Fatal("invalid job queued")
	}
	a, err := s.Submit(s.Defaults())
	if err != nil || a.Params.Interval != 5 {
		t.Fatal(a, err)
	}
	select {
	case id := <-e.started:
		if id != a.ID {
			t.Fatal(id)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("job not started")
	}
	b, err := s.Submit(s.Defaults())
	if err != nil || !s.Cancel(b.ID) || !s.Cancel(a.ID) {
		t.Fatal(b, err)
	}
	s.Close()
	for _, j := range s.List() {
		if j.Status != "cancelled" {
			t.Fatal(j)
		}
	}
	if len(e.started) != 0 {
		t.Fatal("queued task executed after cancellation")
	}
}
