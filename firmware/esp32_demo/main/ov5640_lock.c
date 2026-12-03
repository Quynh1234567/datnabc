#include "ov5640_lock.h"

#include <math.h>
#include <stdio.h>

#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "ov5640_fps.h"

/* Thanh ghi OV5640 (theo datasheet OV5640) */
#define R_AEC_PK_MANUAL 0x3503   /* bit0 = 1: AEC chỉnh tay, bit1 = 1: AGC chỉnh tay */
#define R_EXPO_H        0x3500   /* phơi sáng [19:16] (bit 3:0) */
#define R_EXPO_M        0x3501   /* phơi sáng [15:8] */
#define R_EXPO_L        0x3502   /* phơi sáng [7:0]; 4 bit thấp là phần lẻ → đơn vị 1/16 dòng */
#define R_GAIN_H        0x350A   /* tăng ích [9:8] (bit 1:0) */
#define R_GAIN_L        0x350B   /* tăng ích [7:0]; 16 = 1× */
#define R_AWB_MANUAL    0x3406   /* bit0 = 1: AWB chỉnh tay */
#define R_AWB_R_GAIN    0x3400   /* hệ số AWB chỉnh tay: R 0x3400/01, G 0x3402/03, B 0x3404/05 (12 bit) */
#define R_AWB_CUR_R     0x519F   /* hệ số AWB hiện tại (chỉ đọc): R 0x519F/A0, G 0x51A1/A2, B 0x51A3/A4 */
#define R_VTS_H         0x380E
#define R_VTS_L         0x380F

#define GAIN_MIN 16      /* 1× */
#define GAIN_MAX 0x3FF   /* giới hạn thanh ghi 10 bit */

static int rd(sensor_t *s, int reg) { return s->get_reg(s, reg, 0xFF); }
static void wr(sensor_t *s, int reg, int v) { s->set_reg(s, reg, 0xFF, v & 0xFF); }

static int rd16(sensor_t *s, int hi, int lo)
{
    int a = rd(s, hi), b = rd(s, lo);
    return (a < 0 || b < 0) ? -1 : ((a << 8) | b);
}

static int read_exposure(sensor_t *s)
{
    int h = rd(s, R_EXPO_H), m = rd(s, R_EXPO_M), l = rd(s, R_EXPO_L);
    if (h < 0 || m < 0 || l < 0) return -1;
    return ((h & 0x0F) << 16) | (m << 8) | l;
}

static void write_exposure(sensor_t *s, int e)
{
    wr(s, R_EXPO_H, (e >> 16) & 0x0F);
    wr(s, R_EXPO_M, (e >> 8) & 0xFF);
    wr(s, R_EXPO_L, e & 0xF0);           /* bỏ phần lẻ để mỗi khung đúng số dòng nguyên */
}

static int read_gain(sensor_t *s)
{
    int h = rd(s, R_GAIN_H), l = rd(s, R_GAIN_L);
    if (h < 0 || l < 0) return -1;
    return ((h & 0x03) << 8) | l;
}

static void write_gain(sensor_t *s, int g)
{
    wr(s, R_GAIN_H, (g >> 8) & 0x03);
    wr(s, R_GAIN_L, g & 0xFF);
}

/* Độ sáng trung bình (kênh Y) của n khung, lấy mẫu thưa.
 * bpp = số byte mỗi điểm (1: xám, 2: YUV422), y_off = vị trí byte Y trong cặp (YUYV: 0, UYVY: 1) */
static int s_bpp = 1, s_yoff = 0;
static double mean_brightness(int n)
{
    double acc = 0;
    int got = 0;
    for (int i = 0; i < n; i++) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (!fb) continue;
        uint64_t sum = 0;
        size_t cnt = 0;
        for (size_t k = (size_t)s_yoff; k < fb->len; k += 16 * (size_t)s_bpp) { sum += fb->buf[k]; cnt++; }
        esp_camera_fb_return(fb);
        if (cnt) { acc += (double)sum / cnt; got++; }
    }
    return got ? acc / got : -1;
}

ov5640_lock_result_t ov5640_lock_exposure(int flicker_hz, bool lock_awb, int bytes_per_px, int y_off)
{
    ov5640_lock_result_t r = {0};
    s_bpp = bytes_per_px == 2 ? 2 : 1;
    s_yoff = (s_bpp == 2 && y_off == 1) ? 1 : 0;
    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        printf("#INFO aec_lock=FAIL reason=khong_co_sensor\n");
        return r;
    }

    /* 1. Đo khi camera còn tự chỉnh (AEC/AGC/AWB đang chạy và đã ổn định sau warmup) */
    r.mean_before = mean_brightness(10);
    r.vts = rd16(s, R_VTS_H, R_VTS_L);
    double period_us = ov_cam_measure_period_us(10);
    r.exp_before = read_exposure(s);
    r.gain_before = read_gain(s);
    if (r.vts <= 0 || period_us <= 0 || r.exp_before <= 0 || r.gain_before < 0) {
        printf("#INFO aec_lock=FAIL reason=khong_doc_duoc vts=%d period_us=%.0f exp=%d gain=%d\n",
               r.vts, period_us, r.exp_before, r.gain_before);
        return r;
    }
    r.line_us = period_us / r.vts;
    r.exp_before_ms = r.exp_before / 16.0 * r.line_us / 1000.0;

    /* 2. Làm tròn phơi sáng về bội số của nửa chu kỳ điện lưới (50 Hz → 10 ms) */
    int exp_lines = r.exp_before >> 4;
    if (exp_lines < 1) exp_lines = 1;
    const int max_lines = r.vts - 4;     /* phơi sáng không được dài hơn một khung */
    if (flicker_hz > 0) {
        const double step_us = 1e6 / (2.0 * flicker_hz);
        const int max_steps = (int)floor(max_lines * r.line_us / step_us);
        int steps = (int)lround(exp_lines * r.line_us / step_us);
        if (steps < 1) steps = 1;
        if (max_steps >= 1 && steps > max_steps) steps = max_steps;
        exp_lines = (int)lround(steps * step_us / r.line_us);
    }
    if (exp_lines > max_lines) exp_lines = max_lines;
    r.exp_after = exp_lines << 4;
    r.exp_after_ms = exp_lines * r.line_us / 1000.0;

    /* 3. Bù tăng ích để độ sáng giữ như cũ: gain_mới = gain_cũ × phơi_sáng_cũ / phơi_sáng_mới */
    int g = (int)lround((double)r.gain_before * r.exp_before / r.exp_after);
    if (g < GAIN_MIN) { g = GAIN_MIN; r.gain_clamped = true; }
    if (g > GAIN_MAX) { g = GAIN_MAX; r.gain_clamped = true; }
    r.gain_after = g;

    /* 4. AWB: đọc hệ số hiện tại rồi ghi vào thanh ghi chỉnh tay */
    if (lock_awb) {
        int cr = rd16(s, R_AWB_CUR_R, R_AWB_CUR_R + 1);
        int cg = rd16(s, R_AWB_CUR_R + 2, R_AWB_CUR_R + 3);
        int cb = rd16(s, R_AWB_CUR_R + 4, R_AWB_CUR_R + 5);
        if (cr > 0 && cg > 0 && cb > 0) {
            r.awb_r = cr & 0x0FFF;
            r.awb_g = cg & 0x0FFF;
            r.awb_b = cb & 0x0FFF;
            wr(s, R_AWB_R_GAIN + 0, r.awb_r >> 8); wr(s, R_AWB_R_GAIN + 1, r.awb_r);
            wr(s, R_AWB_R_GAIN + 2, r.awb_g >> 8); wr(s, R_AWB_R_GAIN + 3, r.awb_g);
            wr(s, R_AWB_R_GAIN + 4, r.awb_b >> 8); wr(s, R_AWB_R_GAIN + 5, r.awb_b);
            s->set_reg(s, R_AWB_MANUAL, 0x01, 0x01);
            r.awb_locked = true;
        } else {
            printf("#INFO aec_lock awb=giu_tu_dong reason=khong_doc_duoc_he_so r=%d g=%d b=%d\n", cr, cg, cb);
        }
    }

    /* 5. Chuyển AEC + AGC sang chỉnh tay rồi ghi giá trị đã chốt */
    s->set_reg(s, R_AEC_PK_MANUAL, 0x03, 0x03);
    write_exposure(s, r.exp_after);
    write_gain(s, r.gain_after);

    /* 6. Bỏ vài khung cho thanh ghi có hiệu lực rồi đo lại độ sáng */
    ov_cam_warmup(6);
    r.mean_after = mean_brightness(10);
    r.ok = true;

    printf("#INFO aec_lock=OK flicker_hz=%d vts=%d line_us=%.2f exp_ms=%.2f->%.2f gain=%.2fx->%.2fx%s "
           "awb=%s r=%d g=%d b=%d mean=%.1f->%.1f\n",
           flicker_hz, r.vts, r.line_us, r.exp_before_ms, r.exp_after_ms, r.gain_before / 16.0, r.gain_after / 16.0,
           r.gain_clamped ? "(cham_gioi_han)" : "", r.awb_locked ? "khoa" : "tu_dong", r.awb_r, r.awb_g, r.awb_b,
           r.mean_before, r.mean_after);
    return r;
}

void ov5640_unlock_exposure(void)
{
    sensor_t *s = esp_camera_sensor_get();
    if (!s) return;
    s->set_reg(s, R_AEC_PK_MANUAL, 0x03, 0x00);
    s->set_reg(s, R_AWB_MANUAL, 0x01, 0x00);
    printf("#INFO aec_lock=TAT (tro_lai_tu_dong)\n");
}
