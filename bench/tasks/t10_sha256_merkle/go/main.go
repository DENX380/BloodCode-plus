package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"strings"
)

func main() {
	data, _ := io.ReadAll(os.Stdin)
	lines := strings.Split(string(data), "\n")
	nodes := make([][32]byte, 0, len(lines))
	for _, l := range lines {
		l = strings.TrimSuffix(l, "\r")
		if len(l) > 0 {
			nodes = append(nodes, sha256.Sum256([]byte(l)))
		}
	}
	var root [32]byte
	if len(nodes) == 0 {
		root = sha256.Sum256(nil)
	} else {
		var pair [64]byte
		for len(nodes) > 1 {
			nxt := make([][32]byte, 0, (len(nodes)+1)/2)
			for i := 0; i < len(nodes); i += 2 {
				copy(pair[:32], nodes[i][:])
				if i+1 < len(nodes) {
					copy(pair[32:], nodes[i+1][:])
				} else {
					copy(pair[32:], nodes[i][:])
				}
				nxt = append(nxt, sha256.Sum256(pair[:]))
			}
			nodes = nxt
		}
		root = nodes[0]
	}
	fmt.Println(hex.EncodeToString(root[:]))
}
