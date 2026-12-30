package main

import (
	"bytes"
	"errors"
	"io"
	"os"
	"strconv"
)

var errEval = errors.New("eval")

func isAlpha(b byte) bool { return (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') || b == '_' }
func isAlnum(b byte) bool { return isAlpha(b) || (b >= '0' && b <= '9') }

type parser struct {
	s   []byte
	pos int
	env map[string]int64
}

func (p *parser) skipWS() {
	for p.pos < len(p.s) && (p.s[p.pos] == ' ' || p.s[p.pos] == '\t' || p.s[p.pos] == '\r') {
		p.pos++
	}
}

func (p *parser) parseExpr() (int64, error) {
	acc, err := p.parseTerm()
	if err != nil { return 0, err }
	for {
		p.skipWS()
		if p.pos < len(p.s) && p.s[p.pos] == '+' {
			p.pos++
			rhs, err := p.parseTerm()
			if err != nil { return 0, err }
			acc += rhs
		} else if p.pos < len(p.s) && p.s[p.pos] == '-' {
			p.pos++
			rhs, err := p.parseTerm()
			if err != nil { return 0, err }
			acc -= rhs
		} else {
			break
		}
	}
	return acc, nil
}

func (p *parser) parseTerm() (int64, error) {
	acc, err := p.parseUnary()
	if err != nil { return 0, err }
	for {
		p.skipWS()
		if p.pos < len(p.s) && p.s[p.pos] == '*' {
			p.pos++
			rhs, err := p.parseUnary()
			if err != nil { return 0, err }
			acc *= rhs
		} else if p.pos < len(p.s) && p.s[p.pos] == '/' {
			p.pos++
			rhs, err := p.parseUnary()
			if err != nil || rhs == 0 { return 0, errEval }
			acc /= rhs
		} else {
			break
		}
	}
	return acc, nil
}

func (p *parser) parseUnary() (int64, error) {
	p.skipWS()
	if p.pos < len(p.s) && p.s[p.pos] == '-' {
		p.pos++
		v, err := p.parseUnary()
		return -v, err
	}
	return p.parsePrimary()
}

func (p *parser) parsePrimary() (int64, error) {
	p.skipWS()
	if p.pos >= len(p.s) { return 0, errEval }
	b := p.s[p.pos]
	if b == '(' {
		p.pos++
		v, err := p.parseExpr()
		if err != nil { return 0, err }
		p.skipWS()
		if p.pos >= len(p.s) || p.s[p.pos] != ')' { return 0, errEval }
		p.pos++
		return v, nil
	}
	if b >= '0' && b <= '9' {
		var v int64
		for p.pos < len(p.s) && p.s[p.pos] >= '0' && p.s[p.pos] <= '9' {
			v = v*10 + int64(p.s[p.pos]-'0')
			p.pos++
		}
		return v, nil
	}
	if isAlpha(b) {
		st := p.pos
		for p.pos < len(p.s) && isAlnum(p.s[p.pos]) { p.pos++ }
		v, ok := p.env[string(p.s[st:p.pos])]
		if !ok { return 0, errEval }
		return v, nil
	}
	return 0, errEval
}

func evalLine(line []byte) (int64, error) {
	p := parser{s: line, env: make(map[string]int64, 4)}
	for {
		p.skipWS()
		if p.pos+3 < len(p.s) && string(p.s[p.pos:p.pos+3]) == "let" && !isAlnum(p.s[p.pos+3]) {
			p.pos += 3
			p.skipWS()
			if p.pos >= len(p.s) || !isAlpha(p.s[p.pos]) { return 0, errEval }
			st := p.pos
			for p.pos < len(p.s) && isAlnum(p.s[p.pos]) { p.pos++ }
			name := string(p.s[st:p.pos])
			p.skipWS()
			if p.pos >= len(p.s) || p.s[p.pos] != '=' { return 0, errEval }
			p.pos++
			val, err := p.parseExpr()
			if err != nil { return 0, err }
			p.skipWS()
			if p.pos >= len(p.s) || p.s[p.pos] != ';' { return 0, errEval }
			p.pos++
			p.env[name] = val
		} else {
			break
		}
	}
	v, err := p.parseExpr()
	if err != nil { return 0, err }
	p.skipWS()
	if p.pos != len(p.s) { return 0, errEval }
	return v, nil
}

func main() {
	data, err := io.ReadAll(os.Stdin)
	if err != nil { os.Exit(1) }
	var out bytes.Buffer
	n := len(data)
	at := 0
	for at < n {
		idx := bytes.IndexByte(data[at:], '\n')
		nl := n
		if idx >= 0 { nl = at + idx }
		end := nl
		if end > at && data[end-1] == '\r' { end-- }
		if end > at {
			v, err := evalLine(data[at:end])
			if err != nil { os.Exit(1) }
			out.WriteString(strconv.FormatInt(v, 10))
			out.WriteByte('\n')
		}
		at = nl + 1
	}
	os.Stdout.Write(out.Bytes())
}
