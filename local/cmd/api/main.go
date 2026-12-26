package main

import (
	"log"

	"github.com/chekrzk/Hydroisomerization/local/internal/app"
)

func main() {
	if err := app.Run(); err != nil {
		log.Fatal(err)
	}
}
