import math
import sys

def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    dim = 64
    st = 1
    mat = []
    for _ in range(n):
        row = []
        for _ in range(dim):
            st = (st * 1103515245 + 12345) & 0xFFFFFFFF
            row.append((((st >> 16) % 2001) - 1000) * 0.001)
        mat.append(row)
    q = [mat[0][j] + 0.05 * ((j % 5) - 2) for j in range(dim)]
    qn = math.sqrt(sum(x * x for x in q))
    scores = []
    sqrt = math.sqrt
    for idx, row in enumerate(mat):
        dot = sum(a * b for a, b in zip(row, q))
        rn = sqrt(sum(x * x for x in row))
        sc = dot / (rn * qn) if rn * qn > 1e-12 else 0.0
        scores.append((sc, -idx, idx))
    scores.sort(reverse=True)
    for sc, _, idx in scores[:5]:
        print(f"{idx}:{int(sc * 1000.0)}")

if __name__ == "__main__":
    main()
