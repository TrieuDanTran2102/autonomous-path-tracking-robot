/* Host test for the stale 0x70 watchdog: arm, feed, expire, disarm, tick wrap-around. */
#include <stdio.h>
#include <stdlib.h>

#include "rear_speed_watchdog.h"

static int failures;

static void check(int condition, const char *what)
{
    if (!condition) {
        printf("FAIL: %s\n", what);
        ++failures;
    }
}

int main(void)
{
    rear_speed_watchdog_t w = {0};

    check(!rear_speed_watchdog_expired(&w, 100000U), "a disarmed watchdog never expires");
    rear_speed_watchdog_feed(&w, 5U);
    check(!w.armed, "feeding does not arm it");

    rear_speed_watchdog_arm(&w, 1000U, 500U);
    check(!rear_speed_watchdog_expired(&w, 1500U), "exactly the timeout is still fresh");
    check(rear_speed_watchdog_expired(&w, 1501U), "one tick past the timeout expires");

    rear_speed_watchdog_feed(&w, 1400U);
    check(!rear_speed_watchdog_expired(&w, 1501U), "a fresh 0x70 extends the deadline");
    check(rear_speed_watchdog_expired(&w, 1901U), "and it expires 500 ticks after the feed");

    rear_speed_watchdog_disarm(&w);
    check(!rear_speed_watchdog_expired(&w, 99999U), "disarm (STOP, 0x72, cut) clears it");

    rear_speed_watchdog_arm(&w, 0xFFFFFF00U, 500U);
    check(!rear_speed_watchdog_expired(&w, 0x00000010U), "fresh across the 32-bit wrap");
    check(rear_speed_watchdog_expired(&w, 0x00000100U), "expires across the 32-bit wrap");

    rear_speed_watchdog_arm(&w, 10U, 0U);
    check(rear_speed_watchdog_expired(&w, 12U), "a zero timeout is treated as one tick");

    if (failures) return EXIT_FAILURE;
    puts("rear speed watchdog checks passed");
    return EXIT_SUCCESS;
}
