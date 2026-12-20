/* ocsvm_q.h – hàm quyết định One-Class SVM số nguyên trên CPU, KHỚP TỪNG BIT ocsvm_core.v / Golden Model
 *   f_q = Σ_i α_q[i] · LUT[(Σ_j (x_j − sv_ij)² · GAMMA_Q) >> LUT_SHIFT] − RHO_Q     (LUT = 0 nếu tràn)
 *   anomaly = (f_q < THR_Q)  (mode 0, OC-SVM)  |  (|f_q| > THR_Q)  (mode 1, LS-OC-SVM)
 * Dùng chung trên PC (kiểm tra) và ESP32-S3 (đo thời gian). */
#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int32_t n_sv, dim, lut_size, lut_shift, mode;
    int64_t gamma_q, rho_q, thr_q;
    const int16_t  *sv;      /* n_sv × dim, Q5.10 */
    const int16_t  *alpha;   /* n_sv, Q1.14 */
    const uint16_t *lut;     /* lut_size, exp(−t) Q0.16 */
} ocsvm_q_t;

int64_t ocsvm_decision_q(const ocsvm_q_t *m, const int16_t *x);
int     ocsvm_anomaly_q(const ocsvm_q_t *m, int64_t f_q);

#ifdef __cplusplus
}
#endif
