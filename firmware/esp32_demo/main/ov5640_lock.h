/* Khóa phơi sáng (AEC), tăng ích (AGC) và cân bằng trắng (AWB) của OV5640.
 *
 * Cách làm: để camera tự chỉnh xong (chạy auto vài chục khung), đọc giá trị phơi sáng,
 * tăng ích, hệ số cân bằng trắng hiện tại, rồi chuyển sang chế độ chỉnh tay và ghi lại
 * đúng các giá trị đó → độ sáng ảnh không còn tự thay đổi giữa các khung.
 *
 * Chống nhấp nháy đèn: đèn điện lưới 50 Hz sáng/tối 100 lần mỗi giây (chu kỳ 10 ms).
 * Nếu thời gian phơi sáng là bội số của 10 ms thì khung nào cũng nhận cùng một lượng ánh
 * sáng. Hàm làm tròn thời gian phơi sáng về bội số gần nhất của 10 ms (≥ 10 ms) và bù lại
 * bằng tăng ích để độ sáng ảnh gần như không đổi.
 *
 * Gọi SAU ov5640_set_fps() và ov_cam_warmup() (VTS đã chốt, chu kỳ khung đã ổn định).
 * Chỉ ghi thanh ghi qua SCCB, không đổi định dạng ảnh, độ phân giải, SPI hay UART.
 */
#pragma once
#include <stdbool.h>
#include <stdint.h>

#include "esp_camera.h"

typedef struct {
    bool ok;
    int vts;                 /* số dòng mỗi khung */
    double line_us;          /* thời gian một dòng (µs) = chu kỳ khung / VTS */
    int exp_before;          /* phơi sáng do AEC chọn, đơn vị 1/16 dòng */
    int exp_after;           /* phơi sáng sau khi khóa, đơn vị 1/16 dòng */
    double exp_before_ms, exp_after_ms;
    int gain_before, gain_after;     /* tăng ích, 16 = 1×  */
    bool gain_clamped;               /* tăng ích chạm giới hạn → ảnh có thể tối/sáng hơn trước */
    bool awb_locked;
    int awb_r, awb_g, awb_b;         /* hệ số AWB đã khóa (0x400 = 1×) */
    double mean_before, mean_after;  /* độ sáng TB ảnh trước / sau khi khóa (0–255) */
} ov5640_lock_result_t;

/* flicker_hz: 50 (Việt Nam) → làm tròn phơi sáng về bội số 10 ms; 60 → 8,33 ms; 0 → giữ nguyên.
 * lock_awb:   true → khóa luôn cân bằng trắng.
 * bytes_per_px, y_off: chỉ dùng để đo độ sáng ghi log (xám: 1, 0; YUV422: 2, vị trí byte Y 0 hoặc 1).
 * In log "#INFO aec_lock …". */
ov5640_lock_result_t ov5640_lock_exposure(int flicker_hz, bool lock_awb, int bytes_per_px, int y_off);

/* Trả lại chế độ tự động (dùng khi cần cho camera tự chỉnh lại, ví dụ sau khi đổi đèn). */
void ov5640_unlock_exposure(void);
