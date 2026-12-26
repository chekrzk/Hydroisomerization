package http_test

import (
	"encoding/json"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/rs/zerolog"

	"github.com/chekrzk/Hydroisomerization/local/internal/config"
	"github.com/chekrzk/Hydroisomerization/local/internal/domain"
	"github.com/chekrzk/Hydroisomerization/local/internal/infra/fortran"
	"github.com/chekrzk/Hydroisomerization/local/internal/infra/repository"
	"github.com/chekrzk/Hydroisomerization/local/internal/service"
	transport "github.com/chekrzk/Hydroisomerization/local/internal/transport/http"
)

func TestLocalAPI(t *testing.T) {
	m, err := config.LoadModel(filepath.Join("..", "..", "..", "..", "config.yaml"))
	if err != nil {
		t.Fatal(err)
	}
	d := t.TempDir()
	repo, err := repository.New(d)
	if err != nil {
		t.Fatal(err)
	}
	solver := os.Getenv("HYDRO_TEST_SOLVER")
	runner, err := fortran.New(solver, m, zerolog.Nop())
	if err != nil {
		t.Fatal(err)
	}
	svc, err := service.New(repo, runner, 1, zerolog.Nop())
	if err != nil {
		t.Fatal(err)
	}
	defer svc.Close()
	handler := transport.NewServer(svc, zerolog.Nop()).Handler("127.0.0.1:8080")
	req := func(method, path, body, origin string, want int) string {
		t.Helper()
		r := httptest.NewRequest(method, "http://127.0.0.1:8080"+path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		if origin != "" {
			r.Header.Set("Origin", origin)
		}
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		if w.Code != want {
			t.Fatalf("%s: %d %s", path, w.Code, w.Body.String())
		}
		return w.Body.String()
	}
	if !strings.Contains(req("GET", "/", "", "", 200), "Гидроизомеризация") {
		t.Fatal("no HTML")
	}
	req("POST", "/api/runs", "null", "", 400)
	req("POST", "/api/runs", "{}", "https://example.org", 403)
	req("POST", "/api/runs", `{"Cells":0}`, "", 422)
	req("POST", "/api/runs", `{"TemperatureC":500}`, "", 422)
	req("POST", "/api/runs", `{"Name":"../danger"}`, "", 422)
	req("POST", "/api/runs", `{"solver":"cmd"}`, "", 400)
	if solver == "" {
		t.Log("Set HYDRO_TEST_SOLVER to include native integration")
		return
	}
	var job domain.Job
	err = json.Unmarshal([]byte(req("POST", "/api/runs", `{"Name":"Info","Cells":6,"End":1,"Points":101}`, "", 202)), &job)
	if err != nil {
		t.Fatal(err)
	}
	for limit := time.Now().Add(20 * time.Second); time.Now().Before(limit); {
		job = svc.List()[0]
		if job.Status == "done" || job.Status == "failed" {
			break
		}
		time.Sleep(40 * time.Millisecond)
	}
	if job.Status != "done" {
		t.Fatal(job)
	}
	url := "/api/runs/" + job.ID + "/"
	if rows := strings.Count(req("GET", url+"conversion.csv", "", "", 200), "\n"); rows != 102 {
		t.Fatalf("rows %d", rows)
	}
	req("GET", url+"private.txt", "", "", 404)
	jobs, err := repo.History()
	if err != nil || len(jobs) != 1 || jobs[0].ID != job.ID {
		t.Fatal(jobs, err)
	}
}
