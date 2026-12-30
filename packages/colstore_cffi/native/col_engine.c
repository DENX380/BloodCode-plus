#include <stddef.h>
#include <stdint.h>
#include <float.h>

/*
 * Columnar filter + group-by aggregation kernel:
 *   SELECT group_id, COUNT(*), SUM(val), MIN(val), MAX(val)
 *   FROM tbl
 *   WHERE (flags & flag_mask) == flag_mask AND val >= min_val
 *   GROUP BY group_id
 * Returns total matched rows.
 */
uint64_t forge_col_groupby_agg(
    const uint32_t *group_ids,
    const double *values,
    const uint8_t *flags,
    size_t n_rows,
    uint8_t flag_mask,
    double min_val,
    size_t n_groups,
    int64_t *out_counts,
    double *out_sums,
    double *out_mins,
    double *out_maxs
) {
    if (!group_ids || !values || !flags || !out_counts || !out_sums || !out_mins || !out_maxs || n_groups == 0) {
        return 0;
    }
    for (size_t g = 0; g < n_groups; g++) {
        out_counts[g] = 0;
        out_sums[g] = 0.0;
        out_mins[g] = DBL_MAX;
        out_maxs[g] = -DBL_MAX;
    }
    uint64_t matched = 0;
    for (size_t i = 0; i < n_rows; i++) {
        if ((flags[i] & flag_mask) != flag_mask) continue;
        double v = values[i];
        if (v < min_val) continue;
        uint32_t g = group_ids[i];
        if (g >= n_groups) continue;
        out_counts[g] += 1;
        out_sums[g] += v;
        if (v < out_mins[g]) out_mins[g] = v;
        if (v > out_maxs[g]) out_maxs[g] = v;
        matched += 1;
    }
    for (size_t g = 0; g < n_groups; g++) {
        if (out_counts[g] == 0) {
            out_mins[g] = 0.0;
            out_maxs[g] = 0.0;
        }
    }
    return matched;
}

/*
 * Top-K groups ordered by sum DESC, group_id ASC (ignoring empty groups).
 */
size_t forge_col_topk_groups(
    const int64_t *counts,
    const double *sums,
    size_t n_groups,
    size_t k,
    uint32_t *out_groups,
    double *out_sums
) {
    if (!counts || !sums || !out_groups || !out_sums || n_groups == 0 || k == 0) {
        return 0;
    }
    size_t filled = 0;
    for (size_t g = 0; g < n_groups; g++) {
        if (counts[g] <= 0) continue;
        double s = sums[g];
        size_t pos = filled;
        while (pos > 0) {
            double ps = out_sums[pos - 1];
            uint32_t pg = out_groups[pos - 1];
            if (s > ps || (s == ps && (uint32_t)g < pg)) {
                if (pos < k) {
                    out_sums[pos] = ps;
                    out_groups[pos] = pg;
                }
                pos--;
            } else {
                break;
            }
        }
        if (pos < k) {
            out_sums[pos] = s;
            out_groups[pos] = (uint32_t)g;
            if (filled < k) filled++;
        }
    }
    return filled;
}
