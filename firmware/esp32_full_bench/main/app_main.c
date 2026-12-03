/* =============================================================================
 *  ĐO TOÀN BỘ CHUỖI XỬ LÝ CỦA FPGA KHI CHẠY TRÊN ESP32-S3 (240 MHz, 1 lõi) – mốc so sánh tăng tốc
 *
 *  Chuỗi FPGA làm cho mỗi cặp ảnh xám 160×120 (đã Gauss):
 *      DERIV → HS_ITER (64 vòng) → FEAT (48 z) → OC-SVM (f_q, cờ bất thường)
 *  Firmware này chạy ĐÚNG chuỗi đó bằng số nguyên, KHỚP TỪNG BIT với FPGA/Golden Model, và đo:
 *      • từng khối (trung vị REPEAT lần; OC-SVM lặp OCSVM_LOOP lần mỗi lần đo vì rất nhanh)
 *      • cả chuỗi liền mạch từ 2 ảnh → cờ (như ESP32 tự làm thay FPGA)
 *  Dữ liệu ở SRAM trong (nhanh nhất, nếu đủ chỗ) và ở PSRAM (như firmware thật đang dùng camera).
 *
 *  Véc-tơ:  python scripts/40_esp32_full_vectors.py --config configs/hw.yaml
 *  Log:     BENCH impl=c_int mem=.. stage=<deriv|iter|feat|ocsvm|chain> us_min=.. us_med=.. us_max=..
 *           CHECK …   ·   bảng TOM TAT   ·   KET LUAN   ·   DONE
 * ============================================================================= */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_chip_info.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "hs_core.h"
#include "ocsvm_q.h"

#if __has_include("test_vectors.h") && __has_include("ocsvm_vectors.h")
#include "test_vectors.h"
#include "ocsvm_vectors.h"
#else
#error "Thieu test_vectors.h / ocsvm_vectors.h - chay: python scripts/40_esp32_full_vectors.py --config configs/hw.yaml"
#endif

#define REPEAT 5
#define OCSVM_LOOP 100
#define MAX_RES 16

typedef struct { const char *mem, *stage; int64_t mn, med, mx; } res_t;
static res_t g_res[MAX_RES];
static int g_nres;
static const ocsvm_q_t M = {OV_N_SV, OV_DIM, OV_LUT_SIZE, OV_LUT_SHIFT, OV_MODE, OV_GAMMA_Q, OV_RHO_Q, OV_THR_Q,
                            OV_SV, OV_ALPHA, OV_LUT};

static int cmp64(const void *a, const void *b)
{
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

/* t[] tính bằng µs × scale (scale = OCSVM_LOOP cho OC-SVM → in ra µs của MỘT lần) */
static void record(const char *mem, const char *stage, int64_t *t, int n, int scale)
{
    qsort(t, n, sizeof(int64_t), cmp64);
    res_t r = {mem, stage, t[0], t[n / 2], t[n - 1]};
    if (g_nres < MAX_RES) g_res[g_nres++] = r;
    printf("BENCH impl=c_int mem=%s stage=%s us_min=%.2f us_med=%.2f us_max=%.2f\n", mem, stage,
           (double)r.mn / scale, (double)r.med / scale, (double)r.mx / scale);
    g_res[g_nres - 1].mn = r.mn * 1000 / scale;     /* lưu dạng ns để tóm tắt chính xác cả khối rất nhanh */
    g_res[g_nres - 1].med = r.med * 1000 / scale;
    g_res[g_nres - 1].mx = r.mx * 1000 / scale;
}

static void *alloc(size_t sz, int psram)
{
    return heap_caps_malloc(sz, (psram ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL) | MALLOC_CAP_8BIT);
}

static int bench(int psram)
{
    const char *mem = psram ? "psram" : "sram";
    int16_t *buf = alloc(7 * HS_N * sizeof(int16_t), psram);         /* ix iy it a b u v = 269 KB */
    if (!buf) {
        printf("#INFO mem=%s: khong du bo nho (can %u B, con lon nhat %u B) -> bo qua\n", mem,
               (unsigned)(7 * HS_N * sizeof(int16_t)),
               (unsigned)heap_caps_get_largest_free_block(psram ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL));
        return -1;
    }
    int16_t *ix = buf, *iy = ix + HS_N, *it = iy + HS_N, *a = it + HS_N, *b = a + HS_N, *u = b + HS_N, *v = u + HS_N;
    int32_t sums[HS_DIM];
    int16_t mq[HS_DIM], lq[HS_DIM], z[HS_DIM];
    int64_t t[REPEAT], f = 0;
    volatile int64_t sink = 0;

    for (int r = 0; r < REPEAT; r++) {
        int64_t t0 = esp_timer_get_time();
        hs_deriv(TV_IMG1, TV_IMG2, ix, iy, it, a, b);
        t[r] = esp_timer_get_time() - t0;
        vTaskDelay(1);
    }
    record(mem, "deriv", t, REPEAT, 1);
    for (int r = 0; r < REPEAT; r++) {
        int64_t t0 = esp_timer_get_time();
        hs_iter(ix, iy, it, a, b, u, v, TV_N_ITER);
        t[r] = esp_timer_get_time() - t0;
        vTaskDelay(1);
    }
    record(mem, "iter", t, REPEAT, 1);
    for (int r = 0; r < REPEAT; r++) {
        int64_t t0 = esp_timer_get_time();
        hs_feat(u, v, TV_LUT, TV_LUT_N, TV_MEAN, TV_INV, TV_INV_FRAC, sums, mq, lq, z);
        t[r] = esp_timer_get_time() - t0;
        vTaskDelay(1);
    }
    record(mem, "feat", t, REPEAT, 1);
    for (int r = 0; r < REPEAT; r++) {
        int64_t t0 = esp_timer_get_time();
        for (int k = 0; k < OCSVM_LOOP; k++) sink += ocsvm_decision_q(&M, z);
        t[r] = esp_timer_get_time() - t0;
        vTaskDelay(1);
    }
    record(mem, "ocsvm", t, REPEAT, OCSVM_LOOP);
    f = ocsvm_decision_q(&M, z);
    const int u_ok = memcmp(u, TV_U, sizeof(TV_U)) == 0, v_ok = memcmp(v, TV_V, sizeof(TV_V)) == 0;
    const int z_ok = memcmp(z, TV_Z, sizeof(TV_Z)) == 0;
    const int f_ok = (f == OV_CASE_F) && (ocsvm_anomaly_q(&M, f) == OV_CASE_A);

    /* cả chuỗi liền mạch: 2 ảnh → cờ */
    int an = 0;
    for (int r = 0; r < REPEAT; r++) {
        int64_t t0 = esp_timer_get_time();
        hs_deriv(TV_IMG1, TV_IMG2, ix, iy, it, a, b);
        hs_iter(ix, iy, it, a, b, u, v, TV_N_ITER);
        hs_feat(u, v, TV_LUT, TV_LUT_N, TV_MEAN, TV_INV, TV_INV_FRAC, sums, mq, lq, z);
        an = ocsvm_anomaly_q(&M, ocsvm_decision_q(&M, z));
        t[r] = esp_timer_get_time() - t0;
        vTaskDelay(1);
    }
    record(mem, "chain", t, REPEAT, 1);
    printf("CHECK mem=%s u_ok=%d v_ok=%d z_ok=%d f_ok=%d f_q=%" PRId64 " (Golden %" PRId64 ") co=%d (Golden %d)\n",
           mem, u_ok, v_ok, z_ok, f_ok, f, (int64_t)OV_CASE_F, an, OV_CASE_A);
    heap_caps_free(buf);
    (void)sink;
    return u_ok && v_ok && z_ok && f_ok && an == OV_CASE_A;
}

static int check_ocsvm_tests(void)
{
    int ok = 0, n_ab = 0;
    for (int k = 0; k < OV_N_TEST; k++) {
        const int64_t f = ocsvm_decision_q(&M, OV_TEST_X + k * OV_DIM);
        ok += (f == OV_TEST_F[k]);
        n_ab += ocsvm_anomaly_q(&M, f);
    }
    printf("CHECK ocsvm_test: %d/%d vec-to khop diem Golden (%d bat thuong, %d binh thuong)\n",
           ok, OV_N_TEST, n_ab, OV_N_TEST - n_ab);
    return ok == OV_N_TEST;
}

static int64_t find(const char *mem, const char *stage)
{
    for (int i = 0; i < g_nres; i++)
        if (!strcmp(g_res[i].mem, mem) && !strcmp(g_res[i].stage, stage)) return g_res[i].med;
    return -1;
}

static void summary(void)
{
    const char *mems[] = {"sram", "psram"};
    printf("\n=== TOM TAT TOAN CHUOI (trung vi %d lan, ESP32-S3 %d MHz, 1 loi, N = %d vong, ca %s, %d SV) ===\n",
           REPEAT, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ, TV_N_ITER, TV_CASE, OV_N_SV);
    printf("%-6s %10s %12s %10s %12s %12s %12s\n", "mem", "DERIV ms", "HS_ITER ms", "FEAT ms", "OCSVM ms",
           "Tong4 ms", "CHUOI ms");
    for (int i = 0; i < 2; i++) {
        int64_t d = find(mems[i], "deriv"), it = find(mems[i], "iter"), f = find(mems[i], "feat");
        int64_t o = find(mems[i], "ocsvm"), c = find(mems[i], "chain");
        if (d < 0 || it < 0 || f < 0 || o < 0) continue;
        printf("%-6s %10.2f %12.1f %10.3f %12.4f %12.1f %12.1f\n", mems[i], d / 1e6, it / 1e6, f / 1e6, o / 1e6,
               (d + it + f + o) / 1e6, c > 0 ? c / 1e6 : -1.0);
    }
    printf("(Tong4 = cong 4 khoi do rieng; CHUOI = do lien mach 2 anh -> co, nhu ESP32 tu lam thay FPGA)\n");
}

void app_main(void)
{
    vTaskDelay(pdMS_TO_TICKS(500));
    esp_chip_info_t ci;
    esp_chip_info(&ci);
    printf("\n#INFO bench=full chip=ESP32-S3 cores=%d rev=%d cpu_mhz=%d case=%s n_iter=%d n_sv=%d dim=%d repeat=%d\n",
           ci.cores, ci.revision, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ, TV_CASE, TV_N_ITER, OV_N_SV, OV_DIM, REPEAT);
    printf("#INFO sram_free=%u sram_largest=%u psram_free=%u\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    const int ok_t = check_ocsvm_tests();
    const int ok_s = bench(0);
    const int ok_p = bench(1);
    summary();
    printf("KET LUAN: khop tung bit voi FPGA/Golden (u, v, z, f_q, co): sram=%s psram=%s ocsvm_test=%s\n",
           ok_s > 0 ? "DAT" : (ok_s < 0 ? "-" : "SAI"), ok_p > 0 ? "DAT" : (ok_p < 0 ? "-" : "SAI"),
           ok_t ? "DAT" : "SAI");
    printf("DONE\n");
}
