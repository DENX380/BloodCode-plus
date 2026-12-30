import hashlib
import sys

def main():
    sha = hashlib.sha256
    nodes = [sha(l.encode("utf-8")).digest() for l in sys.stdin.read().splitlines() if l]
    if not nodes:
        print(sha(b"").hexdigest())
        return
    while len(nodes) > 1:
        nxt = []
        n = len(nodes)
        for i in range(0, n, 2):
            left = nodes[i]
            right = nodes[i + 1] if i + 1 < n else left
            nxt.append(sha(left + right).digest())
        nodes = nxt
    print(nodes[0].hex())

if __name__ == "__main__":
    main()
