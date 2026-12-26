#include "rear_speed_watchdog.h"

void rear_speed_watchdog_arm(rear_speed_watchdog_t *w, uint32_t now, uint32_t timeout_ticks)
{
    w->armed = 1U;
    w->last_tick = now;
    w->timeout_ticks = timeout_ticks == 0U ? 1U : timeout_ticks;
}

/* Chỉ một 0x70 được thực thi mới gia hạn; khi chưa bật thì không làm gì. */
void rear_speed_watchdog_feed(rear_speed_watchdog_t *w, uint32_t now)
{
    if (w->armed) w->last_tick = now;
}

void rear_speed_watchdog_disarm(rear_speed_watchdog_t *w)
{
    w->armed = 0U;
}

int rear_speed_watchdog_expired(const rear_speed_watchdog_t *w, uint32_t now)
{
    return w->armed && (uint32_t)(now - w->last_tick) > w->timeout_ticks;
}
