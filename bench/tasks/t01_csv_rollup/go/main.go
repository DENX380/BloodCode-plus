package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strconv"
)

type Acc struct {
	TxCount     uint64
	NetCents    int64
	MaxAbsCents uint64
}

type AccountRow struct {
	Account     string `json:"account"`
	TxCount     uint64 `json:"tx_count"`
	NetCents    int64  `json:"net_cents"`
	MaxAbsCents uint64 `json:"max_abs_cents"`
}

type Summary struct {
	TotalRows uint64       `json:"total_rows"`
	Accounts  []AccountRow `json:"accounts"`
}

func main() {
	if len(os.Args) < 2 {
		os.Exit(1)
	}
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		os.Exit(1)
	}
	stats := make(map[string]*Acc, 64)
	var total uint64
	n := len(data)
	at := 0
	if idx := bytes.IndexByte(data, '\n'); idx >= 0 {
		at = idx + 1
	} else {
		at = n
	}
	for at < n {
		idx := bytes.IndexByte(data[at:], '\n')
		nl := n
		if idx >= 0 {
			nl = at + idx
		}
		end := nl
		if end > at && data[end-1] == '\r' {
			end--
		}
		if end > at {
			line := data[at:end]
			c1 := bytes.IndexByte(line, ',')
			if c1 < 0 { os.Exit(1) }
			c2Rel := bytes.IndexByte(line[c1+1:], ',')
			if c2Rel < 0 { os.Exit(1) }
			c2 := c1 + 1 + c2Rel
			c3Rel := bytes.IndexByte(line[c2+1:], ',')
			if c3Rel < 0 { os.Exit(1) }
			c3 := c2 + 1 + c3Rel

			acct := line[c1+1 : c2]
			cents, err := strconv.ParseInt(string(line[c2+1:c3]), 10, 64)
			if err != nil { os.Exit(1) }
			var mag uint64
			if cents < 0 { mag = uint64(-cents) } else { mag = uint64(cents) }
			total++
			if a, ok := stats[string(acct)]; ok {
				a.TxCount++
				a.NetCents += cents
				if mag > a.MaxAbsCents { a.MaxAbsCents = mag }
			} else {
				stats[string(acct)] = &Acc{TxCount: 1, NetCents: cents, MaxAbsCents: mag}
			}
		}
		at = nl + 1
	}
	rows := make([]AccountRow, 0, len(stats))
	for k, v := range stats {
		rows = append(rows, AccountRow{Account: k, TxCount: v.TxCount, NetCents: v.NetCents, MaxAbsCents: v.MaxAbsCents})
	}
	sort.Slice(rows, func(i, j int) bool { return rows[i].Account < rows[j].Account })
	b, _ := json.Marshal(Summary{TotalRows: total, Accounts: rows})
	fmt.Println(string(b))
}
