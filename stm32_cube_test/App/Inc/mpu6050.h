#ifndef MPU6050_H
#define MPU6050_H
void mpu6050_init(void);
void mpu6050_update(void);
int mpu6050_ready(void);
float mpu6050_yaw(void);
float mpu6050_rate(void);
#endif
