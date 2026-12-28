package http_test

import (
	"encoding/csv"
	"encoding/json"
	"math"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/rs/zerolog"

	"github.com/chekrzk/Hydroisomerization/Go/internal/config"
	"github.com/chekrzk/Hydroisomerization/Go/internal/domain"
	"github.com/chekrzk/Hydroisomerization/Go/internal/infra/fortran"
	"github.com/chekrzk/Hydroisomerization/Go/internal/infra/repository"
	"github.com/chekrzk/Hydroisomerization/Go/internal/service"
	transport "github.com/chekrzk/Hydroisomerization/Go/internal/transport/http"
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
	for _, body := range []string{
		`{"ModelVersion":"V2.1","Km":[0]}`, `{"ModelVersion":"V2.1","Km":[1,2]}`,
		`{"ModelVersion":"V1","Km":[0.00001]}`, `{"ModelVersion":"V9"}`,
	} {
		req("POST", "/api/runs", body, "", 422)
	}
	if solver == "" {
		t.Log("Set HYDRO_TEST_SOLVER to include native integration")
		return
	}
	simulate := func(body string) domain.Job {
		t.Helper()
		var job domain.Job
		err := json.Unmarshal([]byte(req("POST", "/api/runs", body, "", 202)), &job)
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
		return job
	}
	job := simulate(`{"ModelVersion":"V1","Name":"Info","Cells":6,"End":1,"Points":101}`)
	url := "/api/runs/" + job.ID + "/"
	if rows := strings.Count(req("GET", url+"conversion.csv", "", "", 200), "\n"); rows != 102 {
		t.Fatalf("rows %d", rows)
	}
	req("GET", url+"private.txt", "", "", 404)
	jobs, err := repo.History()
	if err != nil || len(jobs) != 1 || jobs[0].ID != job.ID {
		t.Fatal(jobs, err)
	}
	req("GET", url+"film_drop.csv", "", "", 404)
	film := simulate(`{"ModelVersion":"V2.1","Km":[1e-5],"Cells":6,"End":1,"Points":101}`)
	if film.Params.ModelVersion != domain.V21 || len(film.Params.Km) != 1 {
		t.Fatal(film)
	}
	read := func(job domain.Job, name string, n int) [][]string {
		t.Helper()
		data := req("GET", "/api/runs/"+job.ID+"/"+name+".csv", "", "", 200)
		rows, err := csv.NewReader(strings.NewReader(data)).ReadAll()
		if err != nil || len(rows) != n+1 {
			t.Fatal(name, len(rows), err)
		}
		return rows[1:]
	}
	num := func(s string) float64 {
		t.Helper()
		x, err := strconv.ParseFloat(strings.TrimSpace(s), 64)
		if err != nil || math.IsNaN(x) || math.IsInf(x, 0) {
			t.Fatal(s)
		}
		return x
	}
	for _, run := range []domain.Job{job, film} {
		perf := read(run, "performance", 101)
		src := read(run, "average_sources", 101)
		out := read(run, "surface_fluxes", 101)
		if num(perf[0][2]) != 0 || num(perf[100][2]) <= 0 {
			t.Fatal("bad accumulated consumption")
		}
		for i, row := range perf {
			if len(row) != 5 || row[4] != "cvode" || num(row[1]) != -num(src[i][1]) ||
				math.Abs(num(row[3])-num(out[i][2])-num(out[i][3])) > 1e-14 {
				t.Fatal("bad performance", row)
			}
		}
		// Sampling at only the endpoints must not lose the fast initial reaction.
		p := run.Params
		p.Points = 2
		body, err := json.Marshal(p)
		if err != nil {
			t.Fatal(err)
		}
		coarse := simulate(string(body))
		if math.Abs(num(read(coarse, "performance", 2)[1][2])-num(perf[100][2])) > 1e-7 {
			t.Fatal("output-dependent integral")
		}
	}
	// A previous Go run still exposes the table, with a tagged approximation.
	if err := os.Rename(filepath.Join(d, job.ID, "performance.csv"), filepath.Join(d, job.ID, "original.csv")); err != nil {
		t.Fatal(err)
	}
	archive := read(job, "performance", 101)
	if archive[100][4] != "balance_trapezoid" || num(archive[100][2]) <= 0 {
		t.Fatal(archive[100])
	}
	if _, err := os.Stat(filepath.Join(d, job.ID, "performance.csv")); !os.IsNotExist(err) {
		t.Fatal("modified old simulation")
	}
	coeff := read(film, "external_transfer", 15)
	cs := read(film, "surface_concentrations", 101)
	drop := read(film, "film_drop", 101)
	flux := read(film, "surface_fluxes", 101)
	eff := read(film, "overall_effectiveness", 101)
	if num(coeff[0][2]) <= 0 || num(drop[100][1]) <= 0 || strings.TrimSpace(eff[100][2]) != "NaN" {
		t.Fatal("film diagnostics")
	}
	for i, c := range coeff {
		for j := range cs {
			if math.Abs(num(c[3])-num(cs[j][i+1])-num(drop[j][i+1])) > 1e-10 ||
				math.Abs(num(flux[j][i+1])+num(c[1])*num(drop[j][i+1])) > 1e-12 {
				t.Fatal("film balance", i, j)
			}
		}
	}
	limit := simulate(`{"ModelVersion":"V2.1","Km":[1e8],"Cells":6,"End":1,"Points":101}`)
	ref, got := read(job, "averages", 101), read(limit, "averages", 101)
	for i := range ref {
		for j, v := range ref[i] {
			if math.Abs(num(v)-num(got[i][j])) > 1e-7 {
				t.Fatal("V1 limit", i, j)
			}
		}
	}
}
