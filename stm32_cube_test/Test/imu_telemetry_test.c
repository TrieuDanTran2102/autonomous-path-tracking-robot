/* imu_telemetry_step(): when state and gz frames are posted, with stub driver and status. */
#include <assert.h>
#include <stdio.h>

#include "imu_telemetry.h"
#include "mpu6050.h"
#include "status.h"

static mpu6050_state_t state;
static int ready;
static uint32_t count;
static int16_t gz;

mpu6050_state_t mpu6050_state(void) { return state; }
int mpu6050_ready(void) { return ready; }
uint32_t mpu6050_sample_count(void) { return count; }
int16_t mpu6050_gz_mrad_s(void) { return gz; }
int status_post_debug(debug_log_level_t level, const char *format, ...)
{ (void)level; (void)format; return 0; }

static unsigned state_posts, gz_posts;
static uint8_t last_state_posted, last_seq_posted;
static int16_t last_gz_posted;

void status_post_imu_state(uint8_t s) { ++state_posts; last_state_posted = s; }
void status_post_imu_gz(int16_t value, uint8_t seq)
{ ++gz_posts; last_gz_posted = value; last_seq_posted = seq; }

static uint32_t now;
static void step(uint32_t ms) { now += ms; imu_telemetry_step(now); }

static void new_sample(int16_t value) { ++count; gz = value; }

int main(void)
{
    /* First call announces the state even though nothing changed yet. */
    state = MPU6050_ABSENT;
    step(0U);
    assert(state_posts == 1U && last_state_posted == 0U);
    step(500U);
    assert(state_posts == 1U);            /* quiet inside 1 s */
    step(500U);
    assert(state_posts == 2U);            /* repeats every 1 s */

    /* A change is sent at once. */
    state = MPU6050_CALIBRATING;
    step(20U);
    assert(state_posts == 3U && last_state_posted == 1U);
    new_sample(7);                        /* e.g. a sample that is not ready */
    step(20U);
    assert(gz_posts == 0U);               /* never gz before ready */

    state = MPU6050_READY;
    ready = 1;
    step(20U);
    assert(state_posts == 4U && last_state_posted == 2U);
    assert(gz_posts == 0U);               /* same sample count as before: no new sample */

    new_sample(-250);
    step(20U);
    assert(gz_posts == 1U && last_gz_posted == -250 && last_seq_posted == 1U);
    step(20U);
    assert(gz_posts == 1U);               /* one frame per sample only */
    new_sample(300);
    step(20U);
    assert(gz_posts == 2U && last_gz_posted == 300 && last_seq_posted == 2U);

    /* A stale reading (bus hiccup) is not forwarded as if it were fresh. */
    ready = 0;
    new_sample(999);
    step(20U);
    assert(gz_posts == 2U);
    ready = 1;
    new_sample(11);
    step(20U);
    assert(gz_posts == 3U && last_seq_posted == 3U);

    /* seq goes 1..255 and skips 0. */
    for (unsigned i = 0U; i < 252U; ++i) { new_sample((int16_t)i); step(20U); }
    assert(last_seq_posted == 255U);
    new_sample(1);
    step(20U);
    assert(last_seq_posted == 1U);

    /* Losing the sensor is reported as a state change. */
    state = MPU6050_ABSENT;
    step(20U);
    assert(last_state_posted == 0U);

    puts("imu telemetry checks passed");
    return 0;
}
