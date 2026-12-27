#include "imu_telemetry.h"
#include "mpu6050.h"
#include "status.h"

#define STATE_REPEAT_MS 1000U

static uint8_t last_state = 0xFFU;   /* nothing sent yet */
static uint32_t last_state_ms;
static uint32_t last_count;
static uint8_t seq;                  /* 1..255, 0 is reserved */

void imu_telemetry_step(uint32_t now_ms)
{
    uint8_t state = (uint8_t)mpu6050_state();
    uint32_t count = mpu6050_sample_count();

    if (state != last_state || (uint32_t)(now_ms - last_state_ms) >= STATE_REPEAT_MS)
    {
        last_state = state;
        last_state_ms = now_ms;
        status_post_imu_state(state);
    }
    if (count != last_count)
    {
        last_count = count;
        if (state == (uint8_t)MPU6050_READY && mpu6050_ready())
        {
            seq = (seq == 255U) ? 1U : (uint8_t)(seq + 1U);
            status_post_imu_gz(mpu6050_gz_mrad_s(), seq);
        }
    }
}
