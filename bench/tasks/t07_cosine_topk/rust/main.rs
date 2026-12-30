use std::env;

fn main() {
    let n: usize = env::args().nth(1).and_then(|s| s.parse().ok()).unwrap_or(500);
    let dim: usize = 64;
    let mut mat = Vec::with_capacity(n * dim);
    let mut st: u32 = 1;
    for _ in 0..(n * dim) {
        st = st.wrapping_mul(1103515245).wrapping_add(12345);
        let v = ((((st >> 16) % 2001) as i64 - 1000) as f64 * 0.001) as f32;
        mat.push(v);
    }
    let mut q = [0.0f32; 64];
    let mut qn2 = 0.0f32;
    for j in 0..dim {
        let delta = (0.05 * ((j % 5) as i64 - 2) as f64) as f32;
        q[j] = mat[j] + delta;
        qn2 += q[j] * q[j];
    }
    let qn = qn2.sqrt();
    let mut top: Vec<(f32, usize)> = Vec::with_capacity(6);
    for row in 0..n {
        let r = &mat[row * dim..(row + 1) * dim];
        let mut dot = 0.0f32;
        let mut rn2 = 0.0f32;
        for d in 0..dim {
            let rv = r[d];
            dot += rv * q[d];
            rn2 += rv * rv;
        }
        let denom = rn2.sqrt() * qn;
        let sc = if denom > 1e-12 { dot / denom } else { 0.0 };
        top.push((sc, row));
        top.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        if top.len() > 5 { top.pop(); }
    }
    for (sc, id) in top {
        println!("{}:{}", id, (sc as f64 * 1000.0) as i64);
    }
}
