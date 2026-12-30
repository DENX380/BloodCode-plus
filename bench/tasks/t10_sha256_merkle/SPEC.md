# t10_sha256_merkle
Read non-empty lines from `stdin` (stripping trailing `\r`/`\n`).
Compute `leaf[i] = SHA-256(line_utf8_bytes)` (32 raw bytes).
While `len(level) > 1`, build the next level by pairing `(level[2k], level[2k+1])` (if odd count, duplicate the last node) and hashing `SHA-256(left_32B || right_32B)`.
If `stdin` has 0 non-empty lines, output `SHA-256("")`.
Output the single 64-char lowercase hex root hash followed by `\n`.
