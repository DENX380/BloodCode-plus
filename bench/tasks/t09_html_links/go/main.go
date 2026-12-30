package main

import (
	"bufio"
	"io"
	"os"
	"strings"
)

func decodeEntities(s string) string {
	if strings.IndexByte(s, '&') < 0 {
		return s
	}
	var b strings.Builder
	b.Grow(len(s))
	i := 0
	for i < len(s) {
		amp := strings.IndexByte(s[i:], '&')
		if amp < 0 {
			b.WriteString(s[i:])
			break
		}
		b.WriteString(s[i : i+amp])
		i += amp
		rem := s[i:]
		switch {
		case strings.HasPrefix(rem, "&amp;"):
			b.WriteByte('&')
			i += 5
		case strings.HasPrefix(rem, "&lt;"):
			b.WriteByte('<')
			i += 4
		case strings.HasPrefix(rem, "&gt;"):
			b.WriteByte('>')
			i += 4
		case strings.HasPrefix(rem, "&quot;"):
			b.WriteByte('"')
			i += 6
		case strings.HasPrefix(rem, "&#39;"):
			b.WriteByte('\'')
			i += 5
		default:
			b.WriteByte('&')
			i++
		}
	}
	return b.String()
}

func findHref(tag string) (string, bool) {
	idx := strings.Index(tag, `href="`)
	if idx < 0 {
		return "", false
	}
	rest := tag[idx+6:]
	end := strings.IndexByte(rest, '"')
	if end < 0 {
		return "", false
	}
	return decodeEntities(rest[:end]), true
}

func main() {
	data, _ := io.ReadAll(os.Stdin)
	raw := string(data)
	w := bufio.NewWriter(os.Stdout)
	i := 0
	inA := false
	curHref := ""
	var tb strings.Builder

	for i < len(raw) {
		off := strings.IndexByte(raw[i:], '<')
		if off < 0 {
			break
		}
		lt := i + off
		if inA && lt > i {
			tb.WriteString(raw[i:lt])
		}
		if strings.HasPrefix(raw[lt:], "<!--") {
			c := strings.Index(raw[lt+4:], "-->")
			if c < 0 {
				break
			}
			i = lt + 4 + c + 3
			continue
		}
		gtOff := strings.IndexByte(raw[lt+1:], '>')
		if gtOff < 0 {
			break
		}
		gt := lt + 1 + gtOff
		inner := raw[lt+1 : gt]
		if len(inner) >= 2 && (inner[0] == 'a' || inner[0] == 'A') && (inner[1] == ' ' || inner[1] == '\t') {
			if h, ok := findHref(inner); ok {
				inA = true
				curHref = h
				tb.Reset()
			}
		} else if inner == "/a" || inner == "/A" {
			if inA {
				txt := decodeEntities(strings.TrimSpace(tb.String()))
				w.WriteString(curHref)
				w.WriteByte('\t')
				w.WriteString(txt)
				w.WriteByte('\n')
				inA = false
				tb.Reset()
			}
		}
		i = gt + 1
	}
	w.Flush()
}
