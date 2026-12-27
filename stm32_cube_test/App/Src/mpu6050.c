#include "mpu6050.h"
#include "main.h"
#include "stm32f4xx_hal.h"
#include "motor_control.h"
#include "status.h"
#include "system_error.h"
#include <math.h>

extern I2C_HandleTypeDef hi2c1;

#define REG_CONFIG        0x1AU
#define REG_GYRO_CONFIG   0x1BU
#define REG_GYRO_ZOUT_H   0x47U
#define REG_PWR_MGMT_1    0x6BU
#define REG_WHO_AM_I      0x75U
#define WHO_AM_I_MPU6050  0x68U
#define PWR_PLL_X_GYRO    1U     /* wakes the chip and uses the gyro PLL */
#define GYRO_RANGE_500DPS 8U
#define DLPF_21HZ         4U     /* Nyquist 25 Hz at 50 Hz sampling */
#define LSB_PER_DPS       65.5F  /* at +-500 dps */
#define MRAD_PER_DEG      17.453293F

#define SAMPLE_PERIOD_MS  20U    /* 50 Hz */
#define STALE_MS          60U    /* three periods without a good sample */
#define BIAS_SAMPLES      100U   /* about 2 s */
#define BIAS_MOTION_DPS   5.0F   /* still means below this while calibrating */
#define FAIL_LIMIT        8U     /* then back off instead of stalling the loop */
#define RETRY_MS          2000U
#define STREAM_PERIOD_MS  200U   /* 5 Hz */
#define I2C_TIMEOUT_MS    4U

static uint16_t address;         /* 8-bit I2C address, 0 = not found */
static uint8_t calibrated;
static unsigned samples;
static unsigned fails;
static uint32_t last_ms;         /* last sample attempt */
static uint32_t last_good_ms;    /* last successful sample */
static uint32_t next_retry_ms;
static uint32_t next_stream_ms;
static uint8_t stream;
static uint32_t sample_count;
static long probe_hal;           /* last WHO_AM_I read: HAL status */
static unsigned long probe_i2c_err; /* HAL_I2C_GetError after it */
static unsigned probe_id;        /* WHO_AM_I value, if the read worked */
static float bias_sum, bias, yaw, rate;

static int write_register(uint8_t reg, uint8_t value)
{
    return HAL_I2C_Mem_Write(&hi2c1, address, reg, I2C_MEMADD_SIZE_8BIT,
                             &value, 1U, I2C_TIMEOUT_MS) == HAL_OK;
}

static void restart_calibration(void)
{
    samples = 0U;
    bias_sum = 0.0F;
}

static int probe(unsigned address7)
{
    uint8_t id = 0U;
    address = (uint16_t)(address7 << 1);
    long hal = (long)HAL_I2C_Mem_Read(&hi2c1, address, REG_WHO_AM_I,
                                      I2C_MEMADD_SIZE_8BIT, &id, 1U,
                                      I2C_TIMEOUT_MS);
    if (address7 == 0x68U)   /* report 0x68 only; 0x69 must not overwrite it */
    {
        probe_hal = hal;
        probe_i2c_err = (unsigned long)HAL_I2C_GetError(&hi2c1);
        probe_id = id;
    }
    if (hal == (long)HAL_OK &&
        id == WHO_AM_I_MPU6050 &&
        write_register(REG_PWR_MGMT_1, PWR_PLL_X_GYRO) &&
        write_register(REG_GYRO_CONFIG, GYRO_RANGE_500DPS) &&
        write_register(REG_CONFIG, DLPF_21HZ))
        return 1;
    address = 0U;
    return 0;
}

static void on_found(uint32_t now)
{
    calibrated = 0U;
    fails = 0U;
    bias = yaw = rate = 0.0F;
    restart_calibration();
    last_ms = last_good_ms = now;
    (void)STATUS_INFO("imu: MPU6050 found at %s; keep the robot still for 2 s",
                      address == (0x68U << 1) ? "0x68" : "0x69");
}

void mpu6050_init(void)
{
    uint32_t now = HAL_GetTick();
    address = 0U;
    calibrated = 0U;
    fails = 0U;
    bias = yaw = rate = 0.0F;
    restart_calibration();
    next_stream_ms = now;
    if (probe(0x68U) || probe(0x69U))
    {
        on_found(now);
        return;
    }
    next_retry_ms = now + RETRY_MS;
    system_error_raise(SYSTEM_ERROR_IMU_INIT);
    (void)STATUS_WARN("imu: MPU6050 not found on I2C1; retrying every 2 s");
}

static long scaled(float value, float scale)
{
    return lroundf(value * scale);
}

mpu6050_state_t mpu6050_state(void)
{
    if (address == 0U || fails >= FAIL_LIMIT) return MPU6050_ABSENT;
    return calibrated ? MPU6050_READY : MPU6050_CALIBRATING;
}

int mpu6050_ready(void)
{
    return calibrated && address != 0U && HAL_GetTick() - last_good_ms <= STALE_MS;
}

uint32_t mpu6050_sample_count(void) { return sample_count; }
float mpu6050_yaw(void) { return yaw; }
float mpu6050_rate(void) { return rate; }
float mpu6050_bias(void) { return bias; }

int16_t mpu6050_gz_mrad_s(void)
{
    float mrad = rate * MRAD_PER_DEG;
    if (mrad >= 32767.0F) return INT16_MAX;
    if (mrad <= -32768.0F) return INT16_MIN;
    return (int16_t)lroundf(mrad);
}

void mpu6050_print_status(void)
{
    if (address == 0U)
    {
        /* hal: 0 ok, 1 error, 2 busy, 3 timeout. i2c_err bits: 1 BERR,
         * 2 ARLO, 4 NACK (no device answered), 8 OVR, 32 TIMEOUT. A WHO_AM_I
         * other than 104 (0x68) means a different or counterfeit chip. */
        (void)STATUS_INFO("imu: state=0 not found: hal=%ld i2c_err=%lu who_am_i=%u",
                          probe_hal, probe_i2c_err, probe_id);
        return;
    }
    (void)STATUS_INFO("imu: state=%u gz_mrad_s=%ld bias_mdps=%ld yaw_x10=%ld",
                      (unsigned)mpu6050_state(), (long)mpu6050_gz_mrad_s(),
                      scaled(bias, 1000.0F), scaled(yaw, 10.0F));
}

void mpu6050_set_stream(int enabled)
{
    stream = enabled != 0;
    next_stream_ms = HAL_GetTick();
}

static void stream_tick(uint32_t now)
{
    if (!stream || (int32_t)(now - next_stream_ms) < 0) return;
    next_stream_ms = now + STREAM_PERIOD_MS;
    mpu6050_print_status();
}

void mpu6050_update(void)
{
    uint32_t now = HAL_GetTick();
    uint8_t raw[2];

    stream_tick(now);
    if (address == 0U)
    {
        /* Retry only 0x68: AD0 is wired to GND, and each probe can block 4 ms. */
        if ((int32_t)(now - next_retry_ms) < 0) return;
        if (probe(0x68U)) on_found(now);
        else next_retry_ms = now + RETRY_MS;
        return;
    }
    if (fails >= FAIL_LIMIT && (int32_t)(now - next_retry_ms) < 0) return;
    if (now - last_ms < SAMPLE_PERIOD_MS) return;
    last_ms = now;

    if (HAL_I2C_Mem_Read(&hi2c1, address, REG_GYRO_ZOUT_H, I2C_MEMADD_SIZE_8BIT,
                         raw, 2U, I2C_TIMEOUT_MS) != HAL_OK)
    {
        if (fails < 255U) ++fails;
        if (fails >= FAIL_LIMIT) next_retry_ms = now + RETRY_MS;
        if (!calibrated) restart_calibration();
        return;
    }
    fails = 0U;
    uint32_t gap = now - last_good_ms;
    last_good_ms = now;

    float measured = MPU6050_GZ_SIGN * (int16_t)(((uint16_t)raw[0] << 8) | raw[1]) /
                     LSB_PER_DPS;
    if (!calibrated)
    {
        /* Calibration needs a still robot with the motors off, and an
         * unbroken run of samples. Anything else starts it over. */
        if (gap > STALE_MS || motor_control_is_enabled() ||
            fabsf(measured) > BIAS_MOTION_DPS)
        {
            restart_calibration();
            return;
        }
        bias_sum += measured;
        if (++samples == BIAS_SAMPLES)
        {
            bias = bias_sum / (float)BIAS_SAMPLES;
            yaw = rate = 0.0F;
            calibrated = 1U;
            (void)STATUS_INFO("imu: calibrated, bias_mdps=%ld", scaled(bias, 1000.0F));
        }
        return;
    }

    float next_rate = measured - bias;
    /* Keep the bias and resume after a short outage; do not integrate across it. */
    if (gap <= STALE_MS) yaw += (rate + next_rate) * 0.0005F * (float)gap;
    rate = next_rate;
    ++sample_count;
}
