/* ocsvm_q.c – xem ocsvm_q.h. Độ rộng: hiệu 17 bit, tổng bình phương ≤ 40 bit, t = dist·γ ≤ 56 bit → int64. */
#include "ocsvm_q.h"

int64_t ocsvm_decision_q(const ocsvm_q_t *m, const int16_t *x)
{
    int64_t acc = 0;
    for (int i = 0; i < m->n_sv; i++) {
        const int16_t *s = m->sv + (int32_t)i * m->dim;
        int64_t dist = 0;
        for (int j = 0; j < m->dim; j++) {
            const int32_t d = (int32_t)x[j] - (int32_t)s[j];
            dist += (int64_t)d * d;                         /* |d| ≤ 65535 → d² cần 64 bit */
        }
        const uint64_t t = (uint64_t)dist * (uint64_t)m->gamma_q;
        const uint64_t idx = t >> m->lut_shift;
        const int64_t k = (idx < (uint64_t)m->lut_size) ? (int64_t)m->lut[idx] : 0;
        acc += (int64_t)m->alpha[i] * k;
    }
    return acc - m->rho_q;
}

int ocsvm_anomaly_q(const ocsvm_q_t *m, int64_t f_q)
{
    if (m->mode == 1) return (f_q < 0 ? -f_q : f_q) > m->thr_q;
    return f_q < m->thr_q;
}
