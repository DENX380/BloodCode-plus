# t07_cosine_topk
Generate a deterministic `N x 64` `f32` embedding matrix (`N = argv[1]`, using `val = (((i * 1103515245 + 12345) >> 16) % 2001 - 1000) / 1000.0` in 32-bit unsigned wrapping LCG) and query vector = row 0 perturbed (`q[j] = mat[0][j] + 0.05 * ((j % 5) - 2)`).
Compute exact cosine similarity against all `N` rows and output top-5 rows (`id:score_milli` sorted by score descending, id ascending).
