package logging

import (
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/rs/zerolog"
)

func New(home, level string, console io.Writer) (zerolog.Logger, io.Closer, error) {
	var empty zerolog.Logger
	lvl, err := zerolog.ParseLevel(level)
	if err != nil || level == "" {
		return empty, nil, fmt.Errorf("invalid HYDRO_LOG_LEVEL %q", level)
	}
	dir := filepath.Join(home, "logs")
	if err = os.MkdirAll(dir, 0700); err != nil {
		return empty, nil, err
	}
	path := filepath.Join(dir, "hydroiso.log")
	if info, e := os.Stat(path); e == nil && info.Size() > 10<<20 {
		if err = os.Rename(path, path+".1"); err != nil {
			return empty, nil, err
		}
	}
	f, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0600)
	if err != nil {
		return empty, nil, err
	}
	var sink io.Writer = f
	if console != nil {
		pretty := zerolog.ConsoleWriter{Out: console, TimeFormat: time.TimeOnly, NoColor: true}
		sink = zerolog.MultiLevelWriter(f, pretty)
	}
	return zerolog.New(zerolog.SyncWriter(sink)).Level(lvl).With().Timestamp().Logger(), f, nil
}
