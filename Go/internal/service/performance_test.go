package service

import (
	"bytes"
	"encoding/csv"
	"strings"
	"testing"
)

func TestArchivedPerformance(t *testing.T) {
	for _, test := range []struct {
		radius         float64
		lastTime, want string
	}{
		{2, "5", "5,3,14,9,balance_trapezoid"},
		{0, "5", "5,3,10.5,9,rate_trapezoid"},
		{2, "6", ""},
	} {
		var out bytes.Buffer
		rd := func(data string) *csv.Reader { return csv.NewReader(strings.NewReader(data)) }
		inputs := [3]*csv.Reader{
			rd("time_s,n-C16H34\n0,-1\n2,-2\n5,-3\n"),
			rd("time_s,n-C16H34,mono-iso-C16H34,multi-iso-C16H34\n0,0,0,0\n2,-2,2,3\n5,-4,4,5\n"),
			rd("time_s,n-C16H34\n0,10\n2,9\n" + test.lastTime + ",7\n"),
		}
		err := reconstructPerformance(&out, inputs, test.radius)
		if test.want == "" {
			if err == nil {
				t.Fatal("mismatched timestamps accepted")
			}
		} else if err != nil || !strings.HasSuffix(strings.TrimSpace(out.String()), test.want) {
			t.Fatal(err, out.String())
		}
	}
}
