package app

import (
	"github.com/rs/zerolog"
	"os/exec"
	"runtime"
)

func openBrowser(url string, log zerolog.Logger) {
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		cmd = exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", url)
	case "darwin":
		cmd = exec.Command("open", url)
	default:
		cmd = exec.Command("xdg-open", url)
	}
	if err := cmd.Start(); err != nil {
		log.Warn().Err(err).Str("url", url).Msg("Open this address in your browser")
		return
	}
	go cmd.Wait()
	log.Info().Str("url", url).Msg("Browser requested")
}
