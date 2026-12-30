import html
import re
import sys

COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TAG_RE = re.compile(r"<[^>]*>")
ANCHOR_RE = re.compile(r'<[aA][\t ][^>]*?href="([^"]*)"[^>]*>(.*?)</[aA]>', re.S)

def main():
    raw = COMMENT_RE.sub("", sys.stdin.read())
    out = []
    for m in ANCHOR_RE.finditer(raw):
        href = html.unescape(m.group(1))
        txt = html.unescape(TAG_RE.sub("", m.group(2)).strip())
        out.append(f"{href}\t{txt}\n")
    sys.stdout.write("".join(out))

if __name__ == "__main__":
    main()
