/* Host test for the MPU6050 gz driver: real App/Src/mpu6050.c, mocked I2C/clock. */
#include "main.h"
#include "stm32f4xx_hal.h"
#include "mpu6050.h"
#include "debug_log.h"
#include "system_error.h"

#include <assert.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#define ADDR_68 (0x68U << 1)
#define ADDR_69 (0x69U << 1)

I2C_HandleTypeDef hi2c1;
GPIO_TypeDef mock_gpio;

static uint32_t tick_ms;
static int motors_enabled;
static unsigned present_address;   /* 7-bit address that answers, 0 = none */
static uint8_t who_am_i = 0x68U;
static int16_t raw_gz;
static int read_fails;             /* gz reads fail while non-zero */
static unsigned gz_reads;
static unsigned who_reads_68;
static unsigned who_reads_69;
static unsigned writes;
static uint8_t reg_written[256];
static unsigned system_errors;
static unsigned log_lines;
static unsigned warn_lines;
static char last_log[256];

uint32_t HAL_GetTick(void) { return tick_ms; }
int motor_control_is_enabled(void) { return motors_enabled; }
void system_error_raise(system_error_code_t code)
{
    if (code == SYSTEM_ERROR_IMU_INIT) ++system_errors;
}

int status_post_debug(debug_log_level_t level, const char *format, ...)
{
    va_list args;
    va_start(args, format);
    (void)vsnprintf(last_log, sizeof(last_log), format, args);
    va_end(args);
    ++log_lines;
    if (level == DEBUG_LOG_LEVEL_WARNING) ++warn_lines;
    return 1;
}

uint32_t HAL_I2C_GetError(I2C_HandleTypeDef *i2c)
{
    (void)i2c;
    return 4U;   /* NACK */
}

int HAL_I2C_Mem_Write(I2C_HandleTypeDef *i2c, uint16_t address, uint16_t reg,
                      uint16_t reg_size, uint8_t *data, uint16_t size, uint32_t timeout)
{
    (void)i2c; (void)reg_size; (void)size; (void)timeout;
    if (present_address == 0U || address != (uint16_t)(present_address << 1)) return 1;
    reg_written[reg & 0xFFU] = data[0];
    ++writes;
    return HAL_OK;
}

int HAL_I2C_Mem_Read(I2C_HandleTypeDef *i2c, uint16_t address, uint16_t reg,
                     uint16_t reg_size, uint8_t *data, uint16_t size, uint32_t timeout)
{
    (void)i2c; (void)reg_size; (void)timeout;
    if (reg == 0x75U)
    {
        if (address == ADDR_68) ++who_reads_68;
        if (address == ADDR_69) ++who_reads_69;
        if (present_address == 0U || address != (uint16_t)(present_address << 1)) return 1;
        data[0] = who_am_i;
        return HAL_OK;
    }
    assert(reg == 0x47U && size == 2U);
    ++gz_reads;
    if (read_fails > 0) return 1;
    data[0] = (uint8_t)((uint16_t)raw_gz >> 8);
    data[1] = (uint8_t)((uint16_t)raw_gz & 0xFFU);
    return HAL_OK;
}

static void reset_world(unsigned address)
{
    tick_ms = 1000U;
    motors_enabled = 0;
    present_address = address;
    who_am_i = 0x68U;
    raw_gz = 0;
    read_fails = 0;
    gz_reads = who_reads_68 = who_reads_69 = writes = 0U;
    memset(reg_written, 0, sizeof(reg_written));
    system_errors = log_lines = warn_lines = 0U;
    last_log[0] = '\0';
}

/* One loop step the way app_step() calls it: advance the clock and update. */
static void step(uint32_t ms)
{
    tick_ms += ms;
    mpu6050_update();
}

static void run_samples(unsigned count)
{
    for (unsigned i = 0U; i < count; ++i) step(20U);
}

static void calibrate(int16_t offset)
{
    raw_gz = offset;
    run_samples(100U);
}

static void test_init_configures_sensor_and_waits_for_calibration(void)
{
    reset_world(0x68U);
    mpu6050_init();
    assert(mpu6050_state() == MPU6050_CALIBRATING);
    assert(!mpu6050_ready());
    assert(reg_written[0x6B] == 1U);   /* wake, PLL clock */
    assert(reg_written[0x1B] == 8U);   /* +-500 dps */
    assert(reg_written[0x1A] == 4U);   /* DLPF 21 Hz */
    assert(system_errors == 0U);
}

static void test_calibration_needs_100_still_samples_then_ready(void)
{
    reset_world(0x68U);
    mpu6050_init();
    raw_gz = 65;                        /* about 1 dps offset: a normal bias */
    run_samples(99U);
    assert(!mpu6050_ready());
    assert(mpu6050_state() == MPU6050_CALIBRATING);
    step(20U);
    assert(mpu6050_ready());
    assert(mpu6050_state() == MPU6050_READY);
    assert(fabsf(mpu6050_rate()) < 0.01F);
    assert(mpu6050_gz_mrad_s() == 0);
    assert(fabsf(mpu6050_bias() - 65.0F / 65.5F) < 0.001F);
}

static void test_gz_is_bias_corrected_and_reported_in_mrad_per_s(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(65);
    raw_gz = (int16_t)(65 + 655);       /* +10 dps above bias */
    step(20U);
    assert(fabsf(mpu6050_rate() - 10.0F) < 0.001F);
    assert(mpu6050_gz_mrad_s() == 175); /* 10 dps = 174.53 mrad/s */
    raw_gz = (int16_t)(65 - 655);       /* turning right: negative */
    step(20U);
    assert(mpu6050_gz_mrad_s() == -175);
    raw_gz = 32767;                     /* full scale stays inside int16 */
    step(20U);
    assert(mpu6050_gz_mrad_s() > 8000 && mpu6050_gz_mrad_s() < 9000);
}

static void test_sample_count_counts_only_new_calibrated_samples(void)
{
    uint32_t before;
    reset_world(0x68U);
    before = mpu6050_sample_count();        /* the counter never restarts */
    mpu6050_init();
    calibrate(0);
    assert(mpu6050_sample_count() == before);   /* bias samples are not output */
    step(20U);
    assert(mpu6050_sample_count() == before + 1U);
    step(5U);                               /* too soon: no new sample */
    assert(mpu6050_sample_count() == before + 1U);
    read_fails = 1;
    step(20U);                              /* a failed read is not a sample */
    assert(mpu6050_sample_count() == before + 1U);
    read_fails = 0;
    step(20U);
    step(20U);
    assert(mpu6050_sample_count() == before + 3U);
}

static void test_yaw_integrates_the_rate(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(0);
    raw_gz = 655;                       /* steady 10 dps for 1 s */
    run_samples(50U);
    assert(fabsf(mpu6050_yaw() - 9.9F) < 0.2F);
}

static void test_calls_faster_than_20_ms_do_not_touch_the_bus(void)
{
    reset_world(0x68U);
    mpu6050_init();
    unsigned before = gz_reads;
    step(5U);
    step(5U);
    step(5U);
    assert(gz_reads == before);
    step(5U);                           /* 20 ms since the last sample */
    assert(gz_reads == before + 1U);
}

static void test_motion_or_motors_restart_calibration(void)
{
    reset_world(0x68U);
    mpu6050_init();
    raw_gz = 0;
    run_samples(60U);
    raw_gz = 655;                       /* the robot is pushed: 10 dps */
    step(20U);
    raw_gz = 0;
    run_samples(99U);
    assert(!mpu6050_ready());           /* 60 earlier samples were discarded */
    step(20U);
    assert(mpu6050_ready());

    reset_world(0x68U);
    mpu6050_init();
    run_samples(60U);
    motors_enabled = 1;                 /* motors enabled while calibrating */
    step(20U);
    motors_enabled = 0;
    run_samples(99U);
    assert(!mpu6050_ready());
    step(20U);
    assert(mpu6050_ready());
}

static void test_enabling_motors_after_ready_keeps_data_flowing(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(0);
    assert(mpu6050_ready());
    motors_enabled = 1;
    raw_gz = 655;
    run_samples(10U);
    assert(mpu6050_ready());
    assert(mpu6050_gz_mrad_s() == 175);
}

static void test_missing_sensor_warns_once_and_retries_only_0x68(void)
{
    reset_world(0U);
    mpu6050_init();
    assert(mpu6050_state() == MPU6050_ABSENT);
    assert(!mpu6050_ready());
    assert(system_errors == 1U);
    assert(warn_lines == 1U);
    assert(who_reads_68 == 1U && who_reads_69 == 1U);   /* both at boot */

    run_samples(99U);                   /* 1980 ms: still waiting */
    assert(who_reads_68 == 1U);
    step(40U);                          /* 2000 ms since boot probe */
    assert(who_reads_68 == 2U);
    assert(who_reads_69 == 1U);         /* never 0x69 on a retry */
    run_samples(300U);                  /* many more retries */
    assert(who_reads_69 == 1U);
    assert(system_errors == 1U);        /* raised once, not per retry */
    assert(warn_lines == 1U);           /* no log flood */
}

static void test_sensor_connected_later_is_found_and_calibrates(void)
{
    reset_world(0U);
    mpu6050_init();
    step(2000U);
    present_address = 0x68U;
    step(2000U);                        /* next retry finds it */
    assert(mpu6050_state() == MPU6050_CALIBRATING);
    assert(reg_written[0x1B] == 8U);
    run_samples(100U);
    assert(mpu6050_ready());
}

static void test_wrong_chip_id_is_rejected(void)
{
    reset_world(0x68U);
    who_am_i = 0x70U;                   /* an MPU6500, not an MPU6050 */
    mpu6050_init();
    assert(mpu6050_state() == MPU6050_ABSENT);
    assert(system_errors == 1U);
}

static void test_sensor_at_0x69_is_found_at_boot(void)
{
    reset_world(0x69U);
    mpu6050_init();
    assert(mpu6050_state() == MPU6050_CALIBRATING);
}

static void test_short_read_failure_keeps_bias_and_recovers(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(65);
    assert(mpu6050_ready());
    read_fails = 1;
    raw_gz = 65;
    run_samples(6U);                    /* 120 ms with failing reads: stale */
    assert(!mpu6050_ready());
    read_fails = 0;
    step(20U);
    assert(mpu6050_ready());            /* back without a new calibration */
    assert(fabsf(mpu6050_rate()) < 0.01F);
}

static void test_long_outage_backs_off_instead_of_blocking_the_loop(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(0);
    read_fails = 1;
    unsigned before = gz_reads;
    run_samples(100U);                  /* 2 s of a dead bus */
    assert(gz_reads - before <= 8U);    /* not one 4 ms timeout per 20 ms */
    assert(mpu6050_state() == MPU6050_ABSENT);
    read_fails = 0;
    run_samples(110U);                  /* it comes back and keeps its bias */
    assert(mpu6050_ready());
}

static void test_failed_read_while_calibrating_restarts_it(void)
{
    reset_world(0x68U);
    mpu6050_init();
    run_samples(60U);
    read_fails = 1;
    step(20U);                          /* one lost sample, gap still < 60 ms */
    read_fails = 0;
    run_samples(99U);
    assert(!mpu6050_ready());
    step(20U);
    assert(mpu6050_ready());
}

static void test_yaw_is_not_integrated_across_an_outage(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(0);
    raw_gz = 655;
    run_samples(10U);
    float before = mpu6050_yaw();
    read_fails = 1;
    run_samples(6U);                    /* 120 ms with no samples */
    read_fails = 0;
    step(20U);
    assert(mpu6050_ready());
    assert(fabsf(mpu6050_yaw() - before) < 0.01F);
    step(20U);                          /* integration resumes normally */
    assert(mpu6050_yaw() > before + 0.1F);
}

static void test_stream_prints_five_lines_per_second(void)
{
    reset_world(0x68U);
    mpu6050_init();
    calibrate(0);
    log_lines = 0U;
    mpu6050_set_stream(1);
    run_samples(50U);                   /* 1 s */
    assert(log_lines >= 4U && log_lines <= 6U);
    assert(strstr(last_log, "gz_mrad_s=") != NULL);
    assert(strstr(last_log, "state=2") != NULL);
    mpu6050_set_stream(0);
    log_lines = 0U;
    run_samples(50U);
    assert(log_lines == 0U);
}

static void test_status_line_reports_state_even_when_absent(void)
{
    reset_world(0U);
    mpu6050_init();
    mpu6050_print_status();
    assert(strstr(last_log, "state=0") != NULL);
    assert(strstr(last_log, "not found") != NULL);
    assert(strstr(last_log, "i2c_err=4") != NULL);
}

static void test_status_line_shows_wrong_chip_id(void)
{
    reset_world(0x68U);
    who_am_i = 0x70U;   /* e.g. an MPU6500 sold as MPU6050 */
    mpu6050_init();
    mpu6050_print_status();
    assert(strstr(last_log, "who_am_i=112") != NULL);
}

int main(void)
{
    test_init_configures_sensor_and_waits_for_calibration();
    test_calibration_needs_100_still_samples_then_ready();
    test_gz_is_bias_corrected_and_reported_in_mrad_per_s();
    test_sample_count_counts_only_new_calibrated_samples();
    test_yaw_integrates_the_rate();
    test_calls_faster_than_20_ms_do_not_touch_the_bus();
    test_motion_or_motors_restart_calibration();
    test_enabling_motors_after_ready_keeps_data_flowing();
    test_missing_sensor_warns_once_and_retries_only_0x68();
    test_sensor_connected_later_is_found_and_calibrates();
    test_wrong_chip_id_is_rejected();
    test_sensor_at_0x69_is_found_at_boot();
    test_short_read_failure_keeps_bias_and_recovers();
    test_long_outage_backs_off_instead_of_blocking_the_loop();
    test_failed_read_while_calibrating_restarts_it();
    test_yaw_is_not_integrated_across_an_outage();
    test_stream_prints_five_lines_per_second();
    test_status_line_reports_state_even_when_absent();
    test_status_line_shows_wrong_chip_id();
    puts("mpu6050 host tests passed");
    return 0;
}
