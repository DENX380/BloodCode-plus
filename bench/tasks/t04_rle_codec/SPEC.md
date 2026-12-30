# Task t04_rle_codec

Build a binary Run-Length Codec CLI:
`<bin> encode` or `<bin> decode` reading raw bytes from stdin and writing raw bytes to stdout.
Format: sequence of `(count: u8, byte: u8)` pairs where `1 <= count <= 255`.
- Runs longer than 255 bytes are split into chunks of 255 + remainder.
- Empty input encodes to empty output and decodes to empty output.
- `decode` must reject odd-length streams or `count == 0` with non-zero exit code.
