//! Minimal dense linear algebra for the small systems here (<= ~30 unknowns
//! globally, 4 per source). Row-major `Vec<f64>`.

#[derive(Clone, Debug, PartialEq)]
pub struct Mat {
    pub n: usize,
    pub m: usize,
    pub a: Vec<f64>,
}

impl Mat {
    pub fn zeros(n: usize, m: usize) -> Self {
        Self { n, m, a: vec![0.0; n * m] }
    }
    pub fn identity(n: usize) -> Self {
        let mut s = Self::zeros(n, n);
        for i in 0..n {
            s[(i, i)] = 1.0;
        }
        s
    }
    pub fn transpose(&self) -> Mat {
        let mut t = Mat::zeros(self.m, self.n);
        for i in 0..self.n {
            for j in 0..self.m {
                t[(j, i)] = self[(i, j)];
            }
        }
        t
    }
    pub fn mul(&self, b: &Mat) -> Mat {
        assert_eq!(self.m, b.n);
        let mut c = Mat::zeros(self.n, b.m);
        for i in 0..self.n {
            for k in 0..self.m {
                let x = self[(i, k)];
                if x == 0.0 {
                    continue;
                }
                for j in 0..b.m {
                    c.a[i * b.m + j] += x * b.a[k * b.m + j];
                }
            }
        }
        c
    }
    pub fn mul_vec(&self, v: &[f64]) -> Vec<f64> {
        assert_eq!(self.m, v.len());
        (0..self.n).map(|i| (0..self.m).map(|j| self[(i, j)] * v[j]).sum()).collect()
    }
    pub fn col(&self, j: usize) -> Vec<f64> {
        (0..self.n).map(|i| self[(i, j)]).collect()
    }
}

impl std::ops::Index<(usize, usize)> for Mat {
    type Output = f64;
    #[inline]
    fn index(&self, (i, j): (usize, usize)) -> &f64 {
        &self.a[i * self.m + j]
    }
}
impl std::ops::IndexMut<(usize, usize)> for Mat {
    #[inline]
    fn index_mut(&mut self, (i, j): (usize, usize)) -> &mut f64 {
        &mut self.a[i * self.m + j]
    }
}

/// Cholesky factor L (lower) of a symmetric positive-definite matrix.
pub fn cholesky(a: &Mat) -> Option<Mat> {
    let n = a.n;
    let mut l = Mat::zeros(n, n);
    for j in 0..n {
        let mut d = a[(j, j)];
        for k in 0..j {
            d -= l[(j, k)] * l[(j, k)];
        }
        if !(d > 0.0) || !d.is_finite() {
            return None;
        }
        let d = d.sqrt();
        l[(j, j)] = d;
        for i in j + 1..n {
            let mut s = a[(i, j)];
            for k in 0..j {
                s -= l[(i, k)] * l[(j, k)];
            }
            l[(i, j)] = s / d;
        }
    }
    Some(l)
}

pub fn cholesky_solve(l: &Mat, b: &[f64]) -> Vec<f64> {
    let n = l.n;
    let mut y = b.to_vec();
    for i in 0..n {
        let mut s = y[i];
        for k in 0..i {
            s -= l[(i, k)] * y[k];
        }
        y[i] = s / l[(i, i)];
    }
    for i in (0..n).rev() {
        let mut s = y[i];
        for k in i + 1..n {
            s -= l[(k, i)] * y[k];
        }
        y[i] = s / l[(i, i)];
    }
    y
}

/// Solve SPD system; None if not positive definite.
pub fn solve_spd(a: &Mat, b: &[f64]) -> Option<Vec<f64>> {
    cholesky(a).map(|l| cholesky_solve(&l, b))
}

/// Inverse of an SPD matrix.
pub fn inverse_spd(a: &Mat) -> Option<Mat> {
    let l = cholesky(a)?;
    let n = a.n;
    let mut inv = Mat::zeros(n, n);
    let mut e = vec![0.0; n];
    for j in 0..n {
        e.iter_mut().for_each(|x| *x = 0.0);
        e[j] = 1.0;
        let x = cholesky_solve(&l, &e);
        for i in 0..n {
            inv[(i, j)] = x[i];
        }
    }
    Some(inv)
}

/// Symmetric eigen-decomposition (cyclic Jacobi). Returns (eigenvalues
/// ascending, eigenvectors as columns).
pub fn sym_eigen(a: &Mat) -> (Vec<f64>, Mat) {
    let n = a.n;
    let mut a = a.clone();
    let mut v = Mat::identity(n);
    for _sweep in 0..100 {
        let mut off = 0.0;
        for i in 0..n {
            for j in i + 1..n {
                off += a[(i, j)] * a[(i, j)];
            }
        }
        if off < 1e-24 {
            break;
        }
        for p in 0..n {
            for q in p + 1..n {
                let apq = a[(p, q)];
                if apq.abs() < 1e-300 {
                    continue;
                }
                let theta = (a[(q, q)] - a[(p, p)]) / (2.0 * apq);
                let t = theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt());
                let t = if theta == 0.0 { 1.0 } else { t };
                let c = 1.0 / (t * t + 1.0).sqrt();
                let s = t * c;
                for k in 0..n {
                    let akp = a[(k, p)];
                    let akq = a[(k, q)];
                    a[(k, p)] = c * akp - s * akq;
                    a[(k, q)] = s * akp + c * akq;
                }
                for k in 0..n {
                    let apk = a[(p, k)];
                    let aqk = a[(q, k)];
                    a[(p, k)] = c * apk - s * aqk;
                    a[(q, k)] = s * apk + c * aqk;
                }
                for k in 0..n {
                    let vkp = v[(k, p)];
                    let vkq = v[(k, q)];
                    v[(k, p)] = c * vkp - s * vkq;
                    v[(k, q)] = s * vkp + c * vkq;
                }
            }
        }
    }
    let mut idx: Vec<usize> = (0..n).collect();
    idx.sort_by(|&i, &j| a[(i, i)].partial_cmp(&a[(j, j)]).unwrap());
    let vals = idx.iter().map(|&i| a[(i, i)]).collect();
    let mut vs = Mat::zeros(n, n);
    for (c, &i) in idx.iter().enumerate() {
        for k in 0..n {
            vs[(k, c)] = v[(k, i)];
        }
    }
    (vals, vs)
}

/// Orthonormal basis (columns) of the complement of span(cols of `g`) in R^n.
pub fn orth_complement(g: &Mat) -> Mat {
    let n = g.n;
    let mut basis: Vec<Vec<f64>> = Vec::new();
    // Orthonormalise g's columns first.
    let mut gs: Vec<Vec<f64>> = Vec::new();
    for j in 0..g.m {
        let mut v = g.col(j);
        for b in &gs {
            let d: f64 = v.iter().zip(b).map(|(x, y)| x * y).sum();
            v.iter_mut().zip(b).for_each(|(x, y)| *x -= d * y);
        }
        let nrm = v.iter().map(|x| x * x).sum::<f64>().sqrt();
        if nrm > 1e-9 {
            gs.push(v.iter().map(|x| x / nrm).collect());
        }
    }
    let target = n - gs.len();
    for j in 0..n {
        if basis.len() == target {
            break;
        }
        let mut v = vec![0.0; n];
        v[j] = 1.0;
        for _ in 0..2 {
            for b in gs.iter().chain(basis.iter()) {
                let d: f64 = v.iter().zip(b).map(|(x, y)| x * y).sum();
                v.iter_mut().zip(b).for_each(|(x, y)| *x -= d * y);
            }
        }
        let nrm = v.iter().map(|x| x * x).sum::<f64>().sqrt();
        if nrm > 1e-6 {
            basis.push(v.iter().map(|x| x / nrm).collect());
        }
    }
    let mut out = Mat::zeros(n, basis.len());
    for (j, b) in basis.iter().enumerate() {
        for i in 0..n {
            out[(i, j)] = b[i];
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn chol_inverse_eigen() {
        let mut a = Mat::zeros(4, 4);
        let vals = [[4.0, 1.0, 0.5, 0.0], [1.0, 3.0, 0.2, 0.1], [0.5, 0.2, 2.0, 0.3], [0.0, 0.1, 0.3, 1.0]];
        for i in 0..4 {
            for j in 0..4 {
                a[(i, j)] = vals[i][j];
            }
        }
        let inv = inverse_spd(&a).unwrap();
        let p = a.mul(&inv);
        for i in 0..4 {
            for j in 0..4 {
                assert!((p[(i, j)] - if i == j { 1.0 } else { 0.0 }).abs() < 1e-12);
            }
        }
        let (ev, vecs) = sym_eigen(&a);
        for k in 0..4 {
            let v = vecs.col(k);
            let av = a.mul_vec(&v);
            for i in 0..4 {
                assert!((av[i] - ev[k] * v[i]).abs() < 1e-9);
            }
        }
        assert!(ev.windows(2).all(|w| w[0] <= w[1]));
    }
    #[test]
    fn complement_is_orthonormal() {
        let mut g = Mat::zeros(5, 2);
        for i in 0..5 {
            g[(i, 0)] = 1.0;
            g[(i, 1)] = i as f64;
        }
        let c = orth_complement(&g);
        assert_eq!(c.m, 3);
        let ctc = c.transpose().mul(&c);
        let ctg = c.transpose().mul(&g);
        for i in 0..3 {
            for j in 0..3 {
                assert!((ctc[(i, j)] - if i == j { 1.0 } else { 0.0 }).abs() < 1e-12);
            }
            for j in 0..2 {
                assert!(ctg[(i, j)].abs() < 1e-10);
            }
        }
    }
}
