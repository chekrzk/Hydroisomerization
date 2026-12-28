package logging

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestTwoOutputs(t *testing.T) {
	dir := t.TempDir()
	var console bytes.Buffer
	log, closer, err := New(dir, "info", &console)
	if err != nil {
		t.Fatal(err)
	}
	log.Debug().Msg("hidden")
	log.Info().Int("pid", 123).Msg("started")
	closer.Close()
	if !strings.Contains(console.String(), "started") || strings.Contains(console.String(), "hidden") {
		t.Fatal(console.String())
	}
	b, err := os.ReadFile(filepath.Join(dir, "logs", "hydroiso.log"))
	if err != nil {
		t.Fatal(err)
	}
	var entry map[string]any
	if err = json.Unmarshal(b, &entry); err != nil || entry["message"] != "started" || entry["pid"] != float64(123) {
		t.Fatal(string(b), err)
	}
}
