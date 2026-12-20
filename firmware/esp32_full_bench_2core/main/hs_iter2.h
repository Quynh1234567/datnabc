/* hs_iter2.h – HS_ITER chia theo hàng cho nhiều lõi, khớp từng bit hs_iter() (hs_core.c).
 * Mỗi lõi gọi hs_iter_part() với dải hàng [y0, y1) của mình. u, v dùng chung, phải xóa về 0 trước. */
#pragma once
#include <stdint.h>
#include "hs_core.h"

typedef struct {
    volatile int32_t count, sense;   /* rào chắn đảo chiều cho n_threads luồng */
    int32_t n_threads;
} hs_barrier_t;

int32_t hs_iter_part(const int16_t *ix, const int16_t *iy, const int16_t *it, const int16_t *a, const int16_t *b,
                     int16_t *u, int16_t *v, int32_t n_iter, int y0, int y1, hs_barrier_t *bar,
                     uint32_t *wait_cyc);   /* wait_cyc: số chu kỳ chờ ở rào chắn (có thể NULL, PC luôn 0) */
