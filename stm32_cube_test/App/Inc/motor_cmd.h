#ifndef MOTOR_CMD_H
#define MOTOR_CMD_H

#include <stdint.h>
#include "status.h"
#include "uart_protocol.h"

/*
 * Glue giữa UART và API motor (robot_motion.h).
 *
 *   uartTask -> dispatch_command -> motor_cmd_flags() / motor_cmd_post()
 *            -> commandQueue -> taskMotor -> cmd_table[cmd].fn() -> robot_*
 *
 * Bảng cmd_table (trong motor_cmd.c) là nơi DUY NHẤT khai báo lệnh motor:
 * hàm robot_* tương ứng + policy. Thêm lệnh = thêm 1 mã vào uart_command_t
 * và 1 dòng vào bảng.
 *
 * taskMotor là nơi duy nhất gọi robot_* (và app_step()).
 */

/* ---- Policy flags ---- */
#define MCF_KNOWN          (1U << 0)  /* mã lệnh có trong bảng; thiếu bit này => ERR_MOTOR_INVALID_CMD */
#define MCF_MOTION         (1U << 1)  /* phải tới taskMotor (có hàm robot_*) */
#define MCF_BLOCK_FAILSAFE (1U << 2)  /* bị chặn khi link ở FAILSAFE */
#define MCF_EMERGENCY      (1U << 3)  /* đi đường khẩn cấp, không qua queue */
#define MCF_EXIT_FAILSAFE  (1U << 4)  /* lệnh tường minh để thoát FAILSAFE (START) */

typedef struct {
    uint8_t  cmd;           /* uart_command_t */
    uint8_t  seq;
    uint16_t data;          /* tag, hoặc hai phần trăm có dấu cho SET_REAR_SPEED_PERCENT */
    uint32_t timestamp;     /* DWT cycles lúc nhận gói, để tính latency */
} motor_cmd_msg_t;

/* Policy của một mã lệnh; 0 nếu mã không có trong bảng. */
uint8_t motor_cmd_flags(uint8_t cmd);

/* Gọi một lần khi khởi động (sau uart_protocol_init). Tạo queue + taskMotor. */
void motor_cmd_init(void);

/* Gọi từ uartTask. Trả 1 nếu số thứ tự đã được tiếp nhận: lệnh đã vào
 * hàng đợi, dừng khẩn cấp, hoặc bị chặn bởi demo hình vuông. */
int motor_cmd_post(uint8_t cmd, uint16_t data, uint8_t seq, uint32_t rx_cycles);

/* Dừng khẩn cấp, an toàn gọi từ task khác (linkWatchdog, uartTask). */
void motor_cmd_request_stop(void);
void motor_cmd_sequence_gap(void);
int motor_cmd_sync(uint16_t cookie);

void taskMotor_handle(void *argument);

#endif
