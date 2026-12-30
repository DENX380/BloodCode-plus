package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
)

type stat struct {
	count uint64
	bytes uint64
}

func main() {
	data, _ := io.ReadAll(os.Stdin)
	raw := string(data)
	stats := make(map[string]*stat)
	curEv := ""
	var dataBytes, dataLines uint64

	flush := func() {
		if dataLines > 0 {
			name := curEv
			if name == "" {
				name = "message"
			}
			st, ok := stats[name]
			if !ok {
				st = &stat{}
				stats[name] = st
			}
			st.count++
			st.bytes += dataBytes + (dataLines - 1)
			curEv = ""
			dataBytes = 0
			dataLines = 0
		}
	}

	pos := 0
	for pos <= len(raw) {
		nl := strings.IndexByte(raw[pos:], '\n')
		var end int
		if nl < 0 {
			end = len(raw)
		} else {
			end = pos + nl
		}
		line := raw[pos:end]
		if len(line) > 0 && line[len(line)-1] == '\r' {
			line = line[:len(line)-1]
		}
		if len(line) == 0 {
			flush()
		} else if line[0] != ':' {
			k, v := line, ""
			if idx := strings.IndexByte(line, ':'); idx >= 0 {
				k = line[:idx]
				v = line[idx+1:]
				if len(v) > 0 && v[0] == ' ' {
					v = v[1:]
				}
			}
			if k == "data" {
				dataBytes += uint64(len(v))
				dataLines++
			} else if k == "event" {
				curEv = v
			}
		}
		if nl < 0 {
			break
		}
		pos = end + 1
	}
	flush()

	keys := make([]string, 0, len(stats))
	for k := range stats {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	w := bufio.NewWriter(os.Stdout)
	for _, k := range keys {
		st := stats[k]
		fmt.Fprintf(w, "%s %d %d\n", k, st.count, st.bytes)
	}
	w.Flush()
}
