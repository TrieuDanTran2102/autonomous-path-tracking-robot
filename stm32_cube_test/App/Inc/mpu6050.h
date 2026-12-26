#ifndef MPU6050_H
#define MPU6050_H

#include <stdint.h>

/* MPU6050 on I2C1 (PB8 SCL, PB9 SDA), gz only. Mount it flat with +Z up: a
 * positive gz then means the robot turns left (counter-clockwise from above).
 * If it is mounted differently, change MPU6050_GZ_SIGN, not the logic.
 *
 * Current mounting: the pin header faces the front of the robot and the yellow
 * capacitor faces the rear. That turns the board 180 degrees about Z, so the
 * board's +X points to the rear and +Y to the right. This does not change gz,
 * but ax/ay would need both signs flipped: a_forward = -ax, a_left = -ay. */
#define MPU6050_GZ_SIGN (1.0F)

typedef enum
{
    MPU6050_ABSENT = 0,      /* not found, or the bus has stopped answering */
    MPU6050_CALIBRATING = 1, /* found; measuring the gyro bias (robot still) */
    MPU6050_READY = 2        /* bias known; gz is valid */
} mpu6050_state_t;

void mpu6050_init(void);
/* Call often (every app_step); it samples at most once per 20 ms (50 Hz). */
void mpu6050_update(void);

mpu6050_state_t mpu6050_state(void);
/* 1 only when calibrated and the latest sample is fresh. */
int mpu6050_ready(void);
float mpu6050_yaw(void);          /* degrees, integrated from gz since ready */
float mpu6050_rate(void);         /* deg/s, bias removed, + = turning left */
float mpu6050_bias(void);         /* deg/s measured at calibration */
int16_t mpu6050_gz_mrad_s(void);  /* rate in mrad/s, saturated to int16 */
/* Counts every bias-corrected sample (50 Hz once calibrated). A caller that
 * sees the number change knows mpu6050_gz_mrad_s() holds a new sample. */
uint32_t mpu6050_sample_count(void);

/* USART1 diagnostics: one status line now, or one line every 200 ms. */
void mpu6050_print_status(void);
void mpu6050_set_stream(int enabled);

#endif
