// Bộ lọc cảnh báo 5/7 trên FPGA, đúng như smooth_flags() của màn hình demo (44_test_scene_model.py):
// giữ 7 cờ gần nhất (kể cả cờ vừa có); BẬT cảnh báo khi có ≥ 5 cờ, TẮT khi còn ≤ 1 cờ.
module alarm57 (
    input  wire clk,
    input  wire rst_n,
    input  wire en,          // 1 xung mỗi kết quả OC-SVM (svm_done)
    input  wire flag,        // cờ bất thường của kết quả đó
    output reg  alarm,       // trạng thái cảnh báo sau khi cập nhật
    output wire alarm_next   // giá trị alarm sẽ nhận ở cạnh clock có en (để chốt cùng lúc với cờ)
);
    reg  [6:0] h;
    wire [6:0] hn  = {h[5:0], flag};
    wire [2:0] cnt = hn[0] + hn[1] + hn[2] + hn[3] + hn[4] + hn[5] + hn[6];
    assign alarm_next = alarm ? (cnt > 3'd1) : (cnt >= 3'd5);
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin h <= 7'd0; alarm <= 1'b0; end
        else if (en) begin h <= hn; alarm <= alarm_next; end
endmodule
