package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"slices"
	"sort"
)

type RouteData struct {
	Err5xx uint64
	Lats   []uint64
}

type Anomaly struct {
	Route  string `json:"route"`
	Count  uint64 `json:"count"`
	ErrBps uint64 `json:"err_bps"`
	P95Us  uint64 `json:"p95_us"`
}

type Report struct {
	TotalLines uint64    `json:"total_lines"`
	Anomalies  []Anomaly `json:"anomalies"`
}

func parseU64(b []byte) uint64 {
	var v uint64
	for _, c := range b {
		if c >= '0' && c <= '9' { v = v*10 + uint64(c-'0') }
	}
	return v
}

func main() {
	data, err := os.ReadFile(os.Args[1])
	if err != nil { os.Exit(1) }
	routes := make(map[string]*RouteData, 256)
	var total uint64
	n := len(data)
	at := 0
	for at < n {
		idx := bytes.IndexByte(data[at:], '\n')
		nl := n
		if idx >= 0 { nl = at + idx }
		if nl > at {
			line := data[at:nl]
			s1 := bytes.IndexByte(line, ' ')
			s2 := s1 + 1 + bytes.IndexByte(line[s1+1:], ' ')
			s3 := s2 + 1 + bytes.IndexByte(line[s2+1:], ' ')
			s4 := s3 + 1 + bytes.IndexByte(line[s3+1:], ' ')
			rt := line[s2+1 : s3]
			st := parseU64(line[s3+1 : s4])
			lat := parseU64(line[s4+1:])
			var isErr uint64
			if st >= 500 { isErr = 1 }
			total++
			if rd, ok := routes[string(rt)]; ok {
				rd.Err5xx += isErr
				rd.Lats = append(rd.Lats, lat)
			} else {
				routes[string(rt)] = &RouteData{Err5xx: isErr, Lats: []uint64{lat}}
			}
		}
		at = nl + 1
	}
	anoms := make([]Anomaly, 0)
	for rt, rd := range routes {
		slices.Sort(rd.Lats)
		cnt := uint64(len(rd.Lats))
		p95 := rd.Lats[((cnt-1)*95)/100]
		ebps := (rd.Err5xx * 10000) / cnt
		if ebps >= 2000 || p95 >= 150000 {
			anoms = append(anoms, Anomaly{Route: rt, Count: cnt, ErrBps: ebps, P95Us: p95})
		}
	}
	sort.Slice(anoms, func(i, j int) bool {
		if anoms[i].P95Us != anoms[j].P95Us { return anoms[i].P95Us > anoms[j].P95Us }
		return anoms[i].Route < anoms[j].Route
	})
	b, _ := json.Marshal(Report{TotalLines: total, Anomalies: anoms})
	fmt.Println(string(b))
}
