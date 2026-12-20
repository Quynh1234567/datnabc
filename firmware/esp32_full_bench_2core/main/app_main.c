/* =============================================================================
 *  A1 – Chuỗi FPGA chạy trên ESP32-S3 240 MHz: 1 lõi so với 2 lõi (cùng bản build, cùng dữ liệu)
 *
 *  3 biến thể HS_ITER: 1 lõi từ flash (như báo cáo), 1 lõi từ IRAM, 2 lõi từ IRAM (chia hàng 0–59 / 60–119,
 *  chờ nhau 2 lần mỗi vòng, hs_iter2.c). So 2 lõi với 1 lõi CÙNG IRAM mới tách được lợi do chia lõi.
 *  DERIV, FEAT, OC-SVM giữ 1 lõi. Dòng WAIT: thời gian mỗi lõi đứng chờ lõi kia.
 *  Kết quả phải khớp từng bit với FPGA/Golden (u, v, z, f_q, cờ) như esp32_full_bench.
 *
 *  Log:  BENCH impl=c_int var=<1loi_flash|1loi_iram|2loi_iram> mem=<sram|psram> stage=<iter|chain> us_min=.. us_med=.. us_max=..
 *        CHECK …  ·  bảng TOM TAT A1  ·  KET LUAN  ·  DONE
 * ============================================================================= */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_chip_info.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "hs_core.h"
#include "hs_iter2.h"
#include "ocsvm_q.h"
#include "test_vectors.h"
#include "ocsvm_vectors.h"

#define REPEAT 5
#define SPLIT 60   /* hàng chia cho 2 lõi */
#define POWER_ONLY 1  /* 1: bỏ bài đo A1, cấp phát ngay từ đầu rồi chạy vòng đo công suất (đủ RAM trong) */
#define NV 3       /* 0: hs_iter 1 lõi (flash, như báo cáo), 1: hs_iter_part 1 lõi (IRAM), 2: 2 lõi (IRAM) */
static const char *VNAME[NV] = {"1loi_flash", "1loi_iram", "2loi_iram"};

static const ocsvm_q_t M = {OV_N_SV, OV_DIM, OV_LUT_SIZE, OV_LUT_SHIFT, OV_MODE, OV_GAMMA_Q, OV_RHO_Q, OV_THR_Q,
                            OV_SV, OV_ALPHA, OV_LUT};

typedef struct { int16_t *ix, *iy, *it, *a, *b, *u, *v; } bufs_t;
static bufs_t g_job;
static hs_barrier_t g_bar = {0, 0, 2};
static SemaphoreHandle_t g_start, g_done;
static volatile int g_worker_core = -1;
static int64_t g_med[2][NV][2];  /* [mem][biến thể][iter|chain] */
static uint32_t g_wait[2];       /* chu kỳ chờ rào chắn của lõi 0, lõi 1 (lần đo cuối) */

static void worker(void *arg)
{
    (void)arg;
    g_worker_core = xPortGetCoreID();
    for (;;) {
        xSemaphoreTake(g_start, portMAX_DELAY);
        hs_iter_part(g_job.ix, g_job.iy, g_job.it, g_job.a, g_job.b, g_job.u, g_job.v, TV_N_ITER, SPLIT, HS_H, &g_bar,
                     &g_wait[1]);
        xSemaphoreGive(g_done);
    }
}

static void iter2(const bufs_t *s)
{
    memset(s->u, 0, HS_N * sizeof(int16_t));
    memset(s->v, 0, HS_N * sizeof(int16_t));
    g_job = *s;
    g_wait[0] = g_wait[1] = 0;
    xSemaphoreGive(g_start);
    hs_iter_part(s->ix, s->iy, s->it, s->a, s->b, s->u, s->v, TV_N_ITER, 0, SPLIT, &g_bar, &g_wait[0]);
    xSemaphoreTake(g_done, portMAX_DELAY);
}

static int cmp64(const void *a, const void *b)
{
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

static int64_t record(const char *mem, int var, const char *stage, int64_t *t)
{
    qsort(t, REPEAT, sizeof(int64_t), cmp64);
    printf("BENCH impl=c_int var=%s mem=%s stage=%s us_min=%" PRId64 " us_med=%" PRId64 " us_max=%" PRId64 "\n",
           VNAME[var], mem, stage, t[0], t[REPEAT / 2], t[REPEAT - 1]);
    return t[REPEAT / 2];
}

static int bench(int psram)
{
    const char *mem = psram ? "psram" : "sram";
    int16_t *buf = heap_caps_malloc(7 * HS_N * sizeof(int16_t),
                                    (psram ? MALLOC_CAP_SPIRAM : MALLOC_CAP_INTERNAL) | MALLOC_CAP_8BIT);
    if (!buf) { printf("#INFO mem=%s: khong du bo nho -> bo qua\n", mem); return -1; }
    bufs_t s = {buf, buf + HS_N, buf + 2 * HS_N, buf + 3 * HS_N, buf + 4 * HS_N, buf + 5 * HS_N, buf + 6 * HS_N};
    int32_t sums[HS_DIM];
    int16_t mq[HS_DIM], lq[HS_DIM], z[HS_DIM];
    int64_t t[REPEAT];
    int ok = 1;

    hs_deriv(TV_IMG1, TV_IMG2, s.ix, s.iy, s.it, s.a, s.b);
    for (int c = 0; c < NV; c++) {
        for (int pass = 0; pass < 2; pass++) {               /* pass 0: chỉ HS_ITER, pass 1: cả chuỗi */
            for (int r = 0; r < REPEAT; r++) {
                int64_t t0 = esp_timer_get_time();
                if (pass) hs_deriv(TV_IMG1, TV_IMG2, s.ix, s.iy, s.it, s.a, s.b);
                if (c == 0) hs_iter(s.ix, s.iy, s.it, s.a, s.b, s.u, s.v, TV_N_ITER);
                else if (c == 1) {
                    memset(s.u, 0, HS_N * sizeof(int16_t));
                    memset(s.v, 0, HS_N * sizeof(int16_t));
                    hs_iter_part(s.ix, s.iy, s.it, s.a, s.b, s.u, s.v, TV_N_ITER, 0, HS_H, NULL, NULL);
                } else iter2(&s);
                if (pass) {
                    hs_feat(s.u, s.v, TV_LUT, TV_LUT_N, TV_MEAN, TV_INV, TV_INV_FRAC, sums, mq, lq, z);
                    (void)ocsvm_anomaly_q(&M, ocsvm_decision_q(&M, z));
                }
                t[r] = esp_timer_get_time() - t0;
                vTaskDelay(1);
            }
            g_med[psram][c][pass] = record(mem, c, pass ? "chain" : "iter", t);
            if (c == 2 && !pass)
                printf("WAIT mem=%s loi0_cho_ms=%.2f loi1_cho_ms=%.2f (lan do cuoi, %d lan cho moi loi)\n", mem,
                       g_wait[0] / (CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ * 1e3),
                       g_wait[1] / (CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ * 1e3), 2 * TV_N_ITER);
        }
        const int64_t f = ocsvm_decision_q(&M, z);
        const int u_ok = !memcmp(s.u, TV_U, sizeof(TV_U)), v_ok = !memcmp(s.v, TV_V, sizeof(TV_V));
        const int z_ok = !memcmp(z, TV_Z, sizeof(TV_Z));
        const int f_ok = f == OV_CASE_F && ocsvm_anomaly_q(&M, f) == OV_CASE_A;
        printf("CHECK var=%s mem=%s u_ok=%d v_ok=%d z_ok=%d f_ok=%d f_q=%" PRId64 " (Golden %" PRId64 ")\n",
               VNAME[c], mem, u_ok, v_ok, z_ok, f_ok, f, (int64_t)OV_CASE_F);
        ok &= u_ok && v_ok && z_ok && f_ok;
    }
    heap_caps_free(buf);
    return ok;
}

void app_main(void)
{
    vTaskDelay(pdMS_TO_TICKS(500));
    esp_chip_info_t ci;
    esp_chip_info(&ci);
    g_start = xSemaphoreCreateBinary();
    g_done = xSemaphoreCreateBinary();
    xTaskCreatePinnedToCore(worker, "hs_core1", 8192, NULL, 5, NULL, 1);
    vTaskDelay(pdMS_TO_TICKS(50));
    printf("\n#INFO bench=a1_2core chip=ESP32-S3 cores=%d cpu_mhz=%d case=%s n_iter=%d n_sv=%d repeat=%d "
           "main_core=%d worker_core=%d split=%d\n", ci.cores, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ, TV_CASE, TV_N_ITER,
           OV_N_SV, REPEAT, xPortGetCoreID(), g_worker_core, SPLIT);
#if POWER_ONLY
    (void)bench;                                     /* bài đo A1 tắt, tránh cảnh báo hàm không dùng */
#else
    const int ok_s = bench(0), ok_p = bench(1);

    printf("\n=== TOM TAT A1 (trung vi %d lan, ESP32-S3 %d MHz, N = %d vong, ca %s) ===\n", REPEAT,
           CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ, TV_N_ITER, TV_CASE);
    printf("%-6s %-11s %10s %10s %12s %12s\n", "mem", "bien the", "ITER ms", "CHUOI ms", "x ITER/flash",
           "x ITER/iram");
    for (int m = 0; m < 2; m++)
        for (int c = 0; c < NV; c++) {
            const int64_t *g = g_med[m][c];
            if (!g[1]) continue;
            printf("%-6s %-11s %10.2f %10.2f %12.3f %12.3f\n", m ? "psram" : "sram", VNAME[c], g[0] / 1e3, g[1] / 1e3,
                   (double)g_med[m][0][0] / g[0], (double)g_med[m][1][0] / g[0]);
        }
    printf("(don vi ms; CHUOI = DERIV + HS_ITER + FEAT + OC-SVM lien mach; 2 loi chi chia HS_ITER; x = lan nhanh hon)\n");
    printf("KET LUAN: khop tung bit voi FPGA/Golden: sram=%s psram=%s\n",
           ok_s > 0 ? "DAT" : (ok_s < 0 ? "-" : "SAI"), ok_p > 0 ? "DAT" : (ok_p < 0 ? "-" : "SAI"));
    printf("DONE\n");
#endif

    /* Vòng đo công suất: chạy lặp cả chuỗi bản 2 lõi, dữ liệu SRAM (bản nhanh nhất) cho đồng hồ USB đo.
       In số cặp đã chạy mỗi 10 s để tính năng lượng một cặp = P trung bình × thời gian / số cặp. */
    int16_t *pb = heap_caps_malloc(7 * HS_N * sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!pb) { printf("#INFO power_loop: khong du bo nho\n"); return; }
    bufs_t s = {pb, pb + HS_N, pb + 2 * HS_N, pb + 3 * HS_N, pb + 4 * HS_N, pb + 5 * HS_N, pb + 6 * HS_N};
    int32_t sums[HS_DIM];
    int16_t mq[HS_DIM], lq[HS_DIM], z[HS_DIM];
    printf("POWER_LOOP bat_dau var=2loi_iram mem=sram (reset mWh tu luc nay)\n");
    const int64_t t0 = esp_timer_get_time();
    int64_t t_print = t0;
    uint32_t n = 0, bad = 0;
    for (;;) {
        hs_deriv(TV_IMG1, TV_IMG2, s.ix, s.iy, s.it, s.a, s.b);
        iter2(&s);
        hs_feat(s.u, s.v, TV_LUT, TV_LUT_N, TV_MEAN, TV_INV, TV_INV_FRAC, sums, mq, lq, z);
        bad += ocsvm_decision_q(&M, z) != OV_CASE_F;     /* vẫn khớp Golden trong suốt vòng đo */
        if (n == 0)
            printf("CHECK power_loop u_ok=%d v_ok=%d z_ok=%d f_ok=%d\n", !memcmp(s.u, TV_U, sizeof(TV_U)),
                   !memcmp(s.v, TV_V, sizeof(TV_V)), !memcmp(z, TV_Z, sizeof(TV_Z)),
                   ocsvm_decision_q(&M, z) == OV_CASE_F);
        n++;
        vTaskDelay(1);                                   /* nhường CPU cho task watchdog */
        const int64_t now = esp_timer_get_time();
        if (now - t_print >= 10000000) {
            printf("LOOP n=%" PRIu32 " t_s=%.1f ms_moi_cap=%.2f sai=%" PRIu32 "\n", n, (now - t0) / 1e6,
                   (now - t0) / 1e3 / n, bad);
            t_print = now;
        }
    }
}
