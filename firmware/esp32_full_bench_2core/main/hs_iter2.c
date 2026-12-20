/* hs_iter2.c – xem hs_iter2.h. Phần tính từng điểm chép nguyên từ hs_iter() trong hs_core.c. */
#include "hs_iter2.h"
#include <string.h>

#ifdef ESP_PLATFORM            /* ESP32: chạy từ IRAM để 2 lõi không tranh nhau cache lệnh của flash */
#include "esp_attr.h"
#include "esp_cpu.h"
#define HS_IRAM IRAM_ATTR
#define HS_CYC() esp_cpu_get_cycle_count()
#else
#define HS_IRAM
#define HS_CYC() 0u
#endif

#define COEF_FRAC 18
#define FU 6
#define UV_MIN (-4096)
#define UV_MAX 4095
#define AVG_MUL 10923
#define AVG_SHIFT 17

static inline int32_t sat_i32(int32_t x, int32_t lo, int32_t hi) { return x < lo ? lo : (x > hi ? hi : x); }

static HS_IRAM void barrier_wait(hs_barrier_t *b, int32_t *ls, uint32_t *wait_cyc)
{
    const uint32_t c0 = HS_CYC();
    *ls = !*ls;
    if (__atomic_add_fetch(&b->count, 1, __ATOMIC_SEQ_CST) == b->n_threads) {
        __atomic_store_n(&b->count, 0, __ATOMIC_SEQ_CST);
        __atomic_store_n(&b->sense, *ls, __ATOMIC_SEQ_CST);
    } else {
        while (__atomic_load_n(&b->sense, __ATOMIC_ACQUIRE) != *ls) { }
    }
    if (wait_cyc) *wait_cyc += HS_CYC() - c0;
}

/* Một hàng: vòng trong của hs_iter() chép nguyên (p = x). Tách hàm riêng để vòng lặp nóng không phải
 * giữ thêm biến của bản chia lõi (y0, y1, rào chắn…) trong thanh ghi. */
static HS_IRAM __attribute__((noinline)) int32_t hs_row(const int16_t *uu, const int16_t *mu, const int16_t *du,
                                                       const int16_t *uv, const int16_t *mv, const int16_t *dv,
                                                       const int16_t *ix, const int16_t *iy, const int16_t *it,
                                                       const int16_t *a, const int16_t *b, int16_t *u, int16_t *v)
{
    int32_t n_sat = 0;
    for (int x = 0; x < HS_W; x++) {
        const int xl = x > 0 ? x - 1 : x, xr = x + 1 < HS_W ? x + 1 : x;
        const int32_t eu = uu[x] + du[x] + mu[xl] + mu[xr];
        const int32_t cu = uu[xl] + uu[xr] + du[xl] + du[xr];
        const int32_t ev = uv[x] + dv[x] + mv[xl] + mv[xr];
        const int32_t cv = uv[xl] + uv[xr] + dv[xl] + dv[xr];
        const int32_t au = ((2 * eu + cu) * AVG_MUL + (1 << (AVG_SHIFT - 1))) >> AVG_SHIFT;
        const int32_t av = ((2 * ev + cv) * AVG_MUL + (1 << (AVG_SHIFT - 1))) >> AVG_SHIFT;
        const int32_t n = ix[x] * au + iy[x] * av + ((int32_t)it[x] << FU);
        int32_t nu = au - (int32_t)(((int64_t)a[x] * n + (1 << (COEF_FRAC - 1))) >> COEF_FRAC);
        int32_t nv = av - (int32_t)(((int64_t)b[x] * n + (1 << (COEF_FRAC - 1))) >> COEF_FRAC);
        if (nu < UV_MIN || nu > UV_MAX) { n_sat++; nu = sat_i32(nu, UV_MIN, UV_MAX); }
        if (nv < UV_MIN || nv > UV_MAX) { n_sat++; nv = sat_i32(nv, UV_MIN, UV_MAX); }
        u[x] = (int16_t)nu;
        v[x] = (int16_t)nv;
    }
    return n_sat;
}

HS_IRAM int32_t hs_iter_part(const int16_t *ix, const int16_t *iy, const int16_t *it, const int16_t *a, const int16_t *b,
                     int16_t *u, int16_t *v, int32_t n_iter, int y0, int y1, hs_barrier_t *bar,
                     uint32_t *wait_cyc)
{
    int16_t rb_u[3][HS_W], rb_v[3][HS_W];               /* hàng cũ của chính dải này, như hs_iter */
    int16_t up_u[HS_W], up_v[HS_W], dn_u[HS_W], dn_v[HS_W]; /* hàng y0−1 và y1 cũ, thuộc lõi kia */
    const size_t RB = sizeof(rb_u[0]);
    int32_t n_sat = 0, ls = bar ? bar->sense : 0;        /* chưa ai lật sense trước rào đầu tiên */
    for (int32_t k = 0; k < n_iter; k++) {
        if (bar) barrier_wait(bar, &ls, wait_cyc);                 /* lõi kia đã xong vòng k−1 */
        if (y0 > 0) { memcpy(up_u, u + (y0 - 1) * HS_W, RB); memcpy(up_v, v + (y0 - 1) * HS_W, RB); }
        if (y1 < HS_H) { memcpy(dn_u, u + y1 * HS_W, RB); memcpy(dn_v, v + y1 * HS_W, RB); }
        memcpy(rb_u[y0 % 3], u + y0 * HS_W, RB);
        memcpy(rb_v[y0 % 3], v + y0 * HS_W, RB);
        if (bar) barrier_wait(bar, &ls, wait_cyc);                 /* lõi kia đã chép xong hàng biên trước khi ta ghi */
        for (int y = y0; y < y1; y++) {
            if (y + 1 < y1) {
                memcpy(rb_u[(y + 1) % 3], u + (y + 1) * HS_W, RB);
                memcpy(rb_v[(y + 1) % 3], v + (y + 1) * HS_W, RB);
            }
            const int16_t *mu = rb_u[y % 3], *mv = rb_v[y % 3];
            const int16_t *uu = y == 0 ? mu : (y == y0 ? up_u : rb_u[(y - 1) % 3]);
            const int16_t *uv = y == 0 ? mv : (y == y0 ? up_v : rb_v[(y - 1) % 3]);
            const int16_t *du = y == HS_H - 1 ? mu : (y + 1 == y1 ? dn_u : rb_u[(y + 1) % 3]);
            const int16_t *dv = y == HS_H - 1 ? mv : (y + 1 == y1 ? dn_v : rb_v[(y + 1) % 3]);
            const int base = y * HS_W;
            n_sat += hs_row(uu, mu, du, uv, mv, dv, ix + base, iy + base, it + base, a + base, b + base, u + base,
                            v + base);
        }
    }
    return n_sat;
}
