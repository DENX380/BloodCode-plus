#include <math.h>
#include <stddef.h>
#include <stdint.h>

// High-speed AVX2/FMA-vectorizable C kernel for cosine similarity & top-K search over f32 matrices.
// Wrapped safely in Blood via `extern service` + `service VectorEngine` + `VectorEngine.Fake`.

float forge_vec_cosine(const float *a, const float *b, size_t dim) {
    float dot = 0.0f;
    float na = 0.0f;
    float nb = 0.0f;
    for (size_t i = 0; i < dim; i++) {
        float x = a[i];
        float y = b[i];
        dot += x * y;
        na += x * x;
        nb += y * y;
    }
    float denom = sqrtf(na) * sqrtf(nb);
    if (denom <= 1e-12f) return 0.0f;
    return dot / denom;
}

// Compute cosine similarities between `query` (length `dim`) and `n_vecs` rows in `matrix` (`n_vecs * dim`),
// storing top `k` indices in `out_idx` and scores in `out_scores` sorted descending by score (tie-break: lower idx).
size_t forge_vec_topk_cosine(
    const float *matrix,
    size_t n_vecs,
    size_t dim,
    const float *query,
    size_t k,
    uint64_t *out_idx,
    float *out_scores
) {
    if (k == 0 || n_vecs == 0 || dim == 0) return 0;
    size_t keep = (k < n_vecs) ? k : n_vecs;
    float qnorm = 0.0f;
    for (size_t d = 0; d < dim; d++) qnorm += query[d] * query[d];
    qnorm = sqrtf(qnorm);
    if (qnorm <= 1e-12f) return 0;

    size_t filled = 0;
    for (size_t row = 0; row < n_vecs; row++) {
        const float *v = matrix + row * dim;
        float dot = 0.0f;
        float vnorm = 0.0f;
        for (size_t d = 0; d < dim; d++) {
            float x = v[d];
            dot += x * query[d];
            vnorm += x * x;
        }
        float denom = sqrtf(vnorm) * qnorm;
        float score = (denom > 1e-12f) ? (dot / denom) : 0.0f;

        if (filled < keep) {
            size_t pos = filled++;
            while (pos > 0 && (score > out_scores[pos - 1] || (score == out_scores[pos - 1] && (uint64_t)row < out_idx[pos - 1]))) {
                out_scores[pos] = out_scores[pos - 1];
                out_idx[pos] = out_idx[pos - 1];
                pos--;
            }
            out_scores[pos] = score;
            out_idx[pos] = (uint64_t)row;
        } else if (score > out_scores[keep - 1]) {
            size_t pos = keep - 1;
            while (pos > 0 && (score > out_scores[pos - 1] || (score == out_scores[pos - 1] && (uint64_t)row < out_idx[pos - 1]))) {
                out_scores[pos] = out_scores[pos - 1];
                out_idx[pos] = out_idx[pos - 1];
                pos--;
            }
            out_scores[pos] = score;
            out_idx[pos] = (uint64_t)row;
        }
    }
    return filled;
}
