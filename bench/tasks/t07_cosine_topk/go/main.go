package main

import (
	"fmt"
	"math"
	"os"
	"strconv"
)

func main() {
	n := 500
	if len(os.Args) > 1 {
		if v, err := strconv.Atoi(os.Args[1]); err == nil {
			n = v
		}
	}
	const dim = 64
	mat := make([]float32, n*dim)
	var st uint32 = 1
	for i := range mat {
		st = st*1103515245 + 12345
		mat[i] = float32(float64(int64((st>>16)%2001)-1000) * 0.001)
	}
	var q [dim]float32
	var qn2 float32
	for j := 0; j < dim; j++ {
		q[j] = mat[j] + float32(0.05*float64(j%5-2))
		qn2 += q[j] * q[j]
	}
	qn := float32(math.Sqrt(float64(qn2)))
	var topID [5]int
	var topSC [5]float32
	filled := 0
	for row := 0; row < n; row++ {
		r := mat[row*dim : (row+1)*dim]
		var dot, rn2 float32
		for d := 0; d < dim; d++ {
			rv := r[d]
			dot += rv * q[d]
			rn2 += rv * rv
		}
		denom := float32(math.Sqrt(float64(rn2))) * qn
		var sc float32
		if denom > 1e-12 {
			sc = dot / denom
		}
		pos := filled
		for pos > 0 && (sc > topSC[pos-1] || (sc == topSC[pos-1] && row < topID[pos-1])) {
			if pos < 5 {
				topSC[pos] = topSC[pos-1]
				topID[pos] = topID[pos-1]
			}
			pos--
		}
		if pos < 5 {
			topSC[pos] = sc
			topID[pos] = row
			if filled < 5 {
				filled++
			}
		}
	}
	for k := 0; k < filled; k++ {
		fmt.Printf("%d:%d\n", topID[k], int64(float64(topSC[k])*1000.0))
	}
}
