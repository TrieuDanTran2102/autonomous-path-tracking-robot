#include "mpu6050.h"
#include "main.h"
#include "motor_control.h"
#include <math.h>

extern I2C_HandleTypeDef hi2c1;
static uint16_t address;
static unsigned samples;
static uint32_t last_ms;
static float bias_sum, bias, yaw, rate;
#define BIAS_SAMPLES 200U

static int write_register(uint8_t reg, uint8_t value)
{
    return HAL_I2C_Mem_Write(&hi2c1, address, reg, I2C_MEMADD_SIZE_8BIT,
                             &value, 1U, 4U) == HAL_OK;
}

void mpu6050_init(void)
{
    uint8_t id;
    samples = 0U;
    bias_sum = yaw = rate = 0.0F;
    for (unsigned addr = 0x68U; addr <= 0x69U; ++addr)
    {
        address = addr << 1;
        if (HAL_I2C_Mem_Read(&hi2c1, address, 0x75U, I2C_MEMADD_SIZE_8BIT,
                             &id, 1U, 4U) == HAL_OK && id == 0x68U &&
            write_register(0x6BU, 1U) && write_register(0x1BU, 8U) &&
            write_register(0x1AU, 3U))
        {
            last_ms = HAL_GetTick();
            return;
        }
    }
    address = 0U;
}

void mpu6050_update(void)
{
    uint32_t now = HAL_GetTick();
    uint32_t dt = now - last_ms;
    uint8_t raw[2];
    if (!address || dt < 10U) return;
    last_ms = now;
    if (dt > 50U || HAL_I2C_Mem_Read(&hi2c1, address, 0x47U, I2C_MEMADD_SIZE_8BIT,
                                      raw, 2U, 4U) != HAL_OK)
    {
        samples = 0U;
        bias_sum = 0.0F;
        return;
    }
    float measured = (int16_t)(((uint16_t)raw[0] << 8) | raw[1]) / 65.5F;
    if (fabsf(measured) >= 499.0F ||
        (samples < BIAS_SAMPLES && (motor_control_is_enabled() || fabsf(measured) > 5.0F)))
    {
        samples = 0U;
        bias_sum = 0.0F;
        return;
    }
    if (samples < BIAS_SAMPLES)
    {
        bias_sum += measured;
        if (++samples == BIAS_SAMPLES)
        {
            bias = bias_sum / BIAS_SAMPLES;
            yaw = rate = 0.0F;
        }
        return;
    }
    float next_rate = measured - bias;
    yaw += (rate + next_rate) * 0.0005F * dt;
    rate = next_rate;
}

int mpu6050_ready(void) { return samples == BIAS_SAMPLES && HAL_GetTick() - last_ms <= 50U; }
float mpu6050_yaw(void) { return yaw; }
float mpu6050_rate(void) { return rate; }
