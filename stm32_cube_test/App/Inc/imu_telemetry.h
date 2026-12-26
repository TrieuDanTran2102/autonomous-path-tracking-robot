#ifndef IMU_TELEMETRY_H
#define IMU_TELEMETRY_H

#include <stdint.h>

/* Sends the MPU6050 state and gz to the Pi (status 0x43 / 0x42). Call it right
 * after mpu6050_update(). State goes out on every change and once a second;
 * gz goes out once per new sample, and only while the IMU is ready. */
void imu_telemetry_step(uint32_t now_ms);

#endif
