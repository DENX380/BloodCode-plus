# Task t03_expr_eval

Build an integer arithmetic expression evaluator CLI reading one expression per line from stdin (ignoring empty lines).
Grammar:
- Program per line: optional `let <ident> = <expr>;` bindings (0 or more) followed by final `<expr>`.
- Operators: `+`, `-`, `*`, `/` (truncating i64 division), unary `-`, parentheses `(...)`, 64-bit signed integer literals, variable names `[a-zA-Z_][a-zA-Z0-9_]*`.
- Standard precedence: `* /` > `+ -`, left-associative.
- For each valid line print `<value>\n`.
- On syntax error, undefined variable, or division by zero: exit non-zero!
