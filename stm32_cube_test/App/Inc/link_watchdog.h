#ifndef LINK_WATCHDOG_H
#define LINK_WATCHDOG_H

#include <stdint.h>
#include "status.h"

#ifdef __cplusplus
extern "C" {
#endif

#ifndef LINK_WATCHDOG_TIMEOUT_MS
#define LINK_WATCHDOG_TIMEOUT_MS 400U
#endif
#ifndef LINK_CHECK_PERIOD_MS
#define LINK_CHECK_PERIOD_MS     20U
#endif

typedef enum {
    LINK_WAIT = 0,
    LINK_ACTIVE,
    LINK_FAILSAFE
} link_state_t;

typedef enum {
    LINK_EV_NONE = 0,
    LINK_EV_ENTER_FAILSAFE
} link_event_t;

void         link_watchdog_init(void);
void         link_watchdog_start(void);
void         link_watchdog_feed(uint32_t now_ms);
void         link_watchdog_on_start(void);
link_state_t link_get_state(void);
link_event_t link_watchdog_step(uint32_t now_ms);

uint32_t     link_now_ms(void);
uint32_t     link_ms_since_last_valid(void);
void link_watchdog_task(void *argument);

void link_failsafe_enter(void);
void link_failsafe_exit(void);

#ifdef __cplusplus
}
#endif
#endif /* LINK_WATCHDOG_H */