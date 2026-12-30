package main

import (
	"io"
	"os"
)

func main() {
	if len(os.Args) < 2 { os.Exit(1) }
	data, err := io.ReadAll(os.Stdin)
	if err != nil { os.Exit(1) }
	switch os.Args[1] {
	case "encode":
		out := make([]byte, 0, len(data)/2+16)
		n := len(data)
		for i := 0; i < n; {
			b := data[i]
			run := 1
			for i+run < n && data[i+run] == b && run < 255 {
				run++
			}
			out = append(out, byte(run), b)
			i += run
		}
		os.Stdout.Write(out)
	case "decode":
		if len(data)%2 != 0 { os.Exit(1) }
		out := make([]byte, 0, len(data)*2)
		for i := 0; i < len(data); i += 2 {
			cnt := int(data[i])
			if cnt == 0 { os.Exit(1) }
			b := data[i+1]
			for k := 0; k < cnt; k++ {
				out = append(out, b)
			}
		}
		os.Stdout.Write(out)
	default:
		os.Exit(1)
	}
}
