/* pc_check.c – chạy cùng chuỗi DERIV → HS_ITER → FEAT → OC-SVM trên PC để kiểm khớp bit trước khi nạp ESP32.
 * Biên dịch bởi scripts/40_esp32_full_vectors.py (gcc -O2). Không dùng trong firmware. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "hs_core.h"
#include "ocsvm_q.h"
#include "test_vectors.h"
#include "ocsvm_vectors.h"

static double now_ms(void) { return (double)clock() * 1000.0 / CLOCKS_PER_SEC; }

int main(void)
{
    int16_t *buf = malloc(7 * HS_N * sizeof(int16_t));
    int16_t *ix = buf, *iy = ix + HS_N, *it = iy + HS_N, *a = it + HS_N, *b = a + HS_N, *u = b + HS_N, *v = u + HS_N;
    int32_t sums[HS_DIM];
    int16_t mq[HS_DIM], lq[HS_DIM], z[HS_DIM];
    const ocsvm_q_t m = {OV_N_SV, OV_DIM, OV_LUT_SIZE, OV_LUT_SHIFT, OV_MODE, OV_GAMMA_Q, OV_RHO_Q, OV_THR_Q,
                         OV_SV, OV_ALPHA, OV_LUT};
    double t0 = now_ms();
    hs_deriv(TV_IMG1, TV_IMG2, ix, iy, it, a, b);
    hs_iter(ix, iy, it, a, b, u, v, TV_N_ITER);
    hs_feat(u, v, TV_LUT, TV_LUT_N, TV_MEAN, TV_INV, TV_INV_FRAC, sums, mq, lq, z);
    const int64_t f = ocsvm_decision_q(&m, z);
    const double t1 = now_ms();
    const int z_ok = memcmp(z, TV_Z, sizeof(TV_Z)) == 0;
    const int f_ok = f == OV_CASE_F && ocsvm_anomaly_q(&m, f) == OV_CASE_A;
    int nt = 0;
    for (int k = 0; k < OV_N_TEST; k++) nt += ocsvm_decision_q(&m, OV_TEST_X + k * OV_DIM) == OV_TEST_F[k];
    printf("Kiem C tren PC: ca %s z %s, f_q %lld %s, %d/%d vec-to test OC-SVM khop; ca chuoi %.1f ms tren PC\n",
           TV_CASE, z_ok ? "KHOP" : "SAI", (long long)f, f_ok ? "KHOP" : "SAI", nt, OV_N_TEST, t1 - t0);
    free(buf);
    return (z_ok && f_ok && nt == OV_N_TEST) ? 0 : 1;
}
