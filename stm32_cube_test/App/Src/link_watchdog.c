#include "link_watchdog.h"
#include "cmsis_os2.h"
#include "debug_log.h"

#ifndef __weak
#define __weak __attribute__((weak))
#endif

#define LINK_LOCK()    int32_t _lk = osKernelLock()
#define LINK_UNLOCK()  osKernelRestoreLock(_lk)

static volatile link_state_t s_state         = LINK_WAIT;
static volatile uint32_t     s_last_valid_ms = 0;

__weak void link_failsafe_enter(void) {}
__weak void link_failsafe_exit(void)  {}

extern osThreadId_t linkWatchdogHandle;
extern const osThreadAttr_t linkWatchdog_attributes;

void link_watchdog_init(void)
{
    s_state = LINK_WAIT;
    s_last_valid_ms = 0;
    linkWatchdogHandle = osThreadNew(link_watchdog_task, NULL, &linkWatchdog_attributes);
}

link_state_t link_get_state(void) { return s_state; }

/* Frame hợp lệ (kể cả IDLE/STOP/HEARTBEAT/SEQ_DUP): reset watchdog.
 * Frame đầu tiên: WAIT -> ACTIVE. Trong FAILSAFE chỉ cập nhật thời gian. */
void link_watchdog_feed(uint32_t now_ms)
{
    int first = 0;
    {
        LINK_LOCK();
        s_last_valid_ms = now_ms;
        if (s_state == LINK_WAIT) { s_state = LINK_ACTIVE; first = 1; }
        LINK_UNLOCK();
    }   
    if (first) status_post_error(SRC_SYSTEM, EVT_LINK_ACTIVE, 0, 0, 0);
}

/* Chỉ START tường minh mới thoát FAILSAFE. Phải gọi feed() trước đó,
 * nếu không last_valid cũ sẽ khiến step() vào lại FAILSAFE ngay. */
void link_watchdog_on_start(void)
{
    int exited = 0;
    {
        LINK_LOCK();
        if (s_state == LINK_FAILSAFE) { s_state = LINK_ACTIVE; exited = 1; }
        LINK_UNLOCK();
    }
    if (exited) {
        link_failsafe_exit();           /* ngoài đoạn găng */
        /* arg0 = 1: thoát FAILSAFE nhờ START */
        status_post_error(SRC_SYSTEM, EVT_LINK_ACTIVE, 1, 0, 0);
    }
}

/* Logic thuần. Chỉ ACTIVE mới có thể timeout (WAIT không bao giờ timeout). */
link_event_t link_watchdog_step(uint32_t now_ms)
{
    link_event_t ev = LINK_EV_NONE;
    {
        LINK_LOCK();
        if (s_state == LINK_ACTIVE) {
            /* Trừ không dấu (đúng khi tràn 32 bit), ép int32 để frame
             * đến "sau" now_ms (task bị preempt) không thành giá trị khổng lồ */
            int32_t diff = (int32_t)(now_ms - s_last_valid_ms);
            if (diff > 0 && (uint32_t)diff > LINK_WATCHDOG_TIMEOUT_MS) {
                s_state = LINK_FAILSAFE;
                ev = LINK_EV_ENTER_FAILSAFE;
            }
        }
        LINK_UNLOCK();
    }
    if (ev == LINK_EV_ENTER_FAILSAFE) link_failsafe_enter();   /* đúng 1 lần */
    return ev;
}

/* ---- Phần RTOS ---- */
uint32_t link_now_ms(void)
{
    uint32_t tick = osKernelGetTickCount();
    uint32_t freq = osKernelGetTickFreq();
    if (freq == 1000U) return tick;
    /* freq != 1000: có bước nhảy 1 lần khi tick tràn 32 bit (hiếm) */
    return (uint32_t)(((uint64_t)tick * 1000U) / freq); 
}

uint32_t link_ms_since_last_valid(void)
{
    uint32_t last;
    link_state_t st;
    {
        LINK_LOCK();
        last = s_last_valid_ms;
        st = s_state;
        LINK_UNLOCK();
    }
    if (st == LINK_WAIT) return 0xFFFFFFFFU;
    return (uint32_t)(link_now_ms() - last);
}

/* Task riêng, độc lập với uartTask: vẫn chạy khi uartTask bị chặn */
void link_watchdog_task(void *argument)
{
    (void)argument;
    uint32_t period = (uint32_t)(((uint64_t)LINK_CHECK_PERIOD_MS * osKernelGetTickFreq()) / 1000U);
    if (period == 0U) period = 1U;
    uint32_t next = osKernelGetTickCount();
    link_state_t prev = LINK_WAIT;

    for (;;) {
        next += period;
        osDelayUntil(next);
        (void)link_watchdog_step(link_now_ms());

        link_state_t cur = link_get_state();
        if (cur == LINK_FAILSAFE && prev != LINK_FAILSAFE) {
            /* Chỉ nhớ prev khi post thành công: hàng đợi đầy thì 20 ms sau thử lại */
            if (status_post_error(SRC_SYSTEM, EVT_LINK_FAILSAFE,
                                  (uint16_t)LINK_WATCHDOG_TIMEOUT_MS, 0, 0)) {
                prev = LINK_FAILSAFE;
            }
        } else if (cur != LINK_FAILSAFE) {
            prev = cur;                 /* thoát FAILSAFE: cho phép post lần sau */
        }
    }
}
