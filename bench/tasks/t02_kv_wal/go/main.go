package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"sort"
)

func replay(path string) (map[string]string, uint64) {
	kv := make(map[string]string)
	data, err := os.ReadFile(path)
	if err != nil {
		return kv, 0
	}
	var recs uint64
	n := len(data)
	at := 0
	for at < n {
		idx := bytes.IndexByte(data[at:], '\n')
		nl := n
		if idx >= 0 { nl = at + idx }
		if nl > at {
			recs++
			line := data[at:nl]
			t1 := bytes.IndexByte(line, '\t')
			if line[0] == 'P' && t1 >= 0 {
				t2Rel := bytes.IndexByte(line[t1+1:], '\t')
				if t2Rel >= 0 {
					t2 := t1 + 1 + t2Rel
					kv[string(line[t1+1:t2])] = string(line[t2+1:])
				}
			} else if line[0] == 'D' && t1 >= 0 {
				delete(kv, string(line[t1+1:]))
			}
		}
		at = nl + 1
	}
	return kv, recs
}

func appendLine(path, s string) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0644)
	if err != nil { os.Exit(1) }
	defer f.Close()
	if _, err := f.WriteString(s); err != nil { os.Exit(1) }
}

func main() {
	if len(os.Args) < 3 { os.Exit(1) }
	wal, op := os.Args[1], os.Args[2]
	switch op {
	case "put":
		appendLine(wal, "P\t"+os.Args[3]+"\t"+os.Args[4]+"\n")
		fmt.Println("OK")
	case "del":
		appendLine(wal, "D\t"+os.Args[3]+"\n")
		fmt.Println("OK")
	case "get":
		kv, _ := replay(wal)
		v, ok := kv[os.Args[3]]
		if !ok { os.Exit(1) }
		fmt.Println(v)
	case "stats":
		kv, recs := replay(wal)
		b, _ := json.Marshal(struct {
			Live    int    `json:"live"`
			Records uint64 `json:"records"`
		}{len(kv), recs})
		fmt.Println(string(b))
	case "compact":
		kv, _ := replay(wal)
		keys := make([]string, 0, len(kv))
		for k := range kv { keys = append(keys, k) }
		sort.Strings(keys)
		var buf bytes.Buffer
		for _, k := range keys {
			buf.WriteString("P\t")
			buf.WriteString(k)
			buf.WriteByte('\t')
			buf.WriteString(kv[k])
			buf.WriteByte('\n')
		}
		tmp := wal + ".tmp"
		if err := os.WriteFile(tmp, buf.Bytes(), 0644); err != nil { os.Exit(1) }
		if err := os.Rename(tmp, wal); err != nil { os.Exit(1) }
		fmt.Println("OK")
	default:
		os.Exit(1)
	}
}
