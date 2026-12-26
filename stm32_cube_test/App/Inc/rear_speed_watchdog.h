#ifndef REAR_SPEED_WATCHDOG_H
#define REAR_SPEED_WATCHDOG_H

#include <stdint.h>

/* Cắt motor khi Pi ngừng gửi mục tiêu tốc độ 0x70 trong lúc điều tốc qua UART đang bật.
 * Heartbeat vẫn có thể đến khi bộ bám đường trên Pi bị treo, nên watchdog liên kết
 * (400 ms) không bắt được trường hợp này. */
#ifndef REAR_SPEED_TARGET_TIMEOUT_MS
#define REAR_SPEED_TARGET_TIMEOUT_MS 500U
#endif

typedef struct {
    uint8_t armed;
    uint32_t last_tick;
    uint32_t timeout_ticks;
} rear_speed_watchdog_t;

/* Logic thuần, đúng khi bộ đếm tick tràn 32 bit. Người gọi tự khóa khi cần. */
void rear_speed_watchdog_arm(rear_speed_watchdog_t *w, uint32_t now, uint32_t timeout_ticks);
void rear_speed_watchdog_feed(rear_speed_watchdog_t *w, uint32_t now);
void rear_speed_watchdog_disarm(rear_speed_watchdog_t *w);
int rear_speed_watchdog_expired(const rear_speed_watchdog_t *w, uint32_t now);

#endif
