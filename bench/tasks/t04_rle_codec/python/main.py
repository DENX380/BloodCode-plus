import sys

mode = sys.argv[1]
data = sys.stdin.buffer.read()
out = bytearray()

if mode == "encode":
    n = len(data)
    i = 0
    while i < n:
        b = data[i]
        run = 1
        while i + run < n and data[i + run] == b and run < 255:
            run += 1
        out.append(run)
        out.append(b)
        i += run
elif mode == "decode":
    if len(data) % 2 != 0:
        sys.exit(1)
    for i in range(0, len(data), 2):
        cnt = data[i]
        if cnt == 0:
            sys.exit(1)
        out.extend(bytes([data[i + 1]]) * cnt)
else:
    sys.exit(1)

sys.stdout.buffer.write(out)
