#include "app_main.h"
#include "encoder.h"
#include "motor_control.h"
#include "imu_telemetry.h"
#include "mpu6050.h"
#include "motor_console.h"
#include "robot_motion.h"
#include "speed_controller.h"
#include "status.h"
#include "system_error.h"
#include "main.h"
#include <math.h>

#define CONTROL_PERIOD_MS 10U
#define REAR_TELEMETRY_PERIOD_MS 200U
static uint32_t previous_sample_ms;
static uint32_t previous_telemetry_ms;
static uint8_t telemetry_seq;
static speed_controller_pair_t speed_controllers;

/* Wheel tangential speed in mm/s from a filtered RPM, saturated to int16. The
 * wheel diameter comes from encoder_set_wheel_diameter_m(), so it stays the
 * single source of truth. The speed loop itself keeps working in RPM. */
static int16_t rpm_to_speed_mm_s(float rpm)
{
    float mm_s = roundf(encoder_rpm_to_speed_mps(rpm) * 1000.0F);
    if (mm_s >= 32767.0F) return INT16_MAX;
    if (mm_s <= -32768.0F) return INT16_MIN;
    return (int16_t)mm_s;
}

/* Signed percent currently on the driver inputs: front low byte, rear high. */
static uint16_t applied_pwm_pair(motor_id_t front, motor_id_t rear)
{
    int8_t f = (int8_t)lroundf(motor_control_get_applied(front) * 100.0F);
    int8_t r = (int8_t)lroundf(motor_control_get_applied(rear) * 100.0F);
    return (uint16_t)((uint8_t)f | ((uint16_t)(uint8_t)r << 8));
}

extern UART_HandleTypeDef huart1;

void app_init(void)
{
    if (motor_control_init() != MOTOR_CONTROL_OK)
    {
        system_error_raise(SYSTEM_ERROR_MOTOR_INIT);
        Error_Handler();
    }
    if (encoder_init() != 0)
    {
        system_error_raise(SYSTEM_ERROR_ENCODER_INIT);
        Error_Handler();
    }

    /* Measured with two 10-wheel-revolution trials (TIM encoder in x4 mode). */
    if ((encoder_set_counts_per_wheel_rev(MOTOR_REAR_LEFT, 2142.0F) != 0) ||
        (encoder_set_counts_per_wheel_rev(MOTOR_REAR_RIGHT, 2142.0F) != 0) ||
        (encoder_set_wheel_diameter_m(0.065F) != 0))
    {
        system_error_raise(SYSTEM_ERROR_ENCODER_INIT);
        Error_Handler();
    }

    /* Motors on the left side are physically mirrored relative to the right side. */
    if ((motor_control_set_inverted(MOTOR_FRONT_LEFT, 1) != MOTOR_CONTROL_OK) ||
        (motor_control_set_inverted(MOTOR_REAR_LEFT, 1) != MOTOR_CONTROL_OK))
    {
        system_error_raise(SYSTEM_ERROR_MOTOR_INIT);
        Error_Handler();
    }

    /* The encoder sign must match the motor command: the P speed loop runs away otherwise.
     * Bench 2026-12-27: with REAR_LEFT on TIM2 and REAR_RIGHT on TIM4, TIM2 had to be the
     * inverted one. Bench 2026-12-28: the cables are crossed (see encoder.c), so REAR_LEFT is now
     * TIM4 and REAR_RIGHT is TIM2, and the flags follow the timers: TIM2 (now RIGHT) inverted,
     * TIM4 (now LEFT) not. Recheck on the bench after the swap: a forward command must read
     * positive on both wheels before the speed loop is armed. */
    encoder_set_inverted(MOTOR_REAR_LEFT, 0);
    encoder_set_inverted(MOTOR_REAR_RIGHT, 1);

    /* The P speed loop remains disarmed until an explicit UART/GUI command. */
    speed_controller_pair_init(&speed_controllers);

    previous_sample_ms = HAL_GetTick();
    previous_telemetry_ms = previous_sample_ms;
    speed_controller_start(&speed_controllers, previous_sample_ms);
    motor_console_init(&huart1);
    motor_console_set_speed_controllers(&speed_controllers);
    mpu6050_init(); /* a missing MPU only warns; the robot still runs */
    (void)STATUS_INFO("application initialized; PWM outputs are disabled");
}

void app_step(void)
{
    uint32_t now_ms = HAL_GetTick();
    motor_control_result_t motor_result = motor_control_update(now_ms);
    if (motor_result != MOTOR_CONTROL_OK)
    {
        (void)STATUS_WARN("motor update failed: %s",
                                motor_control_result_name(motor_result));
    }
    uint32_t elapsed_ms = (uint32_t)(now_ms - previous_sample_ms);
    if (elapsed_ms >= CONTROL_PERIOD_MS)
    {
        previous_sample_ms = now_ms;
        encoder_update((float)elapsed_ms * 0.001F);
    }

    if (speed_controller_update_due(&speed_controllers, now_ms) != 0)
    {
        /* Use the 10-ms encoder EMA as feedback to avoid applying raw count
         * quantization directly to PWM. */
        (void)speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_LEFT,
                                            encoder_get_filtered_rpm(MOTOR_REAR_LEFT));
        (void)speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_RIGHT,
                                            encoder_get_filtered_rpm(MOTOR_REAR_RIGHT));
        (void)speed_controller_update_p(&speed_controllers);
    }

    mpu6050_update();
    imu_telemetry_step(now_ms);
    motor_console_process(now_ms);

    if ((uint32_t)(now_ms - previous_telemetry_ms) >= REAR_TELEMETRY_PERIOD_MS)
    {
        previous_telemetry_ms = now_ms;
        robot_rear_speed_status_t rear;
        if (robot_get_rear_speed_status(&rear) == ROBOT_OK &&
            isfinite(rear.left_filtered_rpm) && isfinite(rear.right_filtered_rpm))
        {
            telemetry_seq = telemetry_seq == 255U ? 1U : telemetry_seq + 1U;
            status_post_motor_sample(rpm_to_speed_mm_s(rear.left_filtered_rpm),
                                     rpm_to_speed_mm_s(rear.right_filtered_rpm),
                                     applied_pwm_pair(MOTOR_FRONT_LEFT, MOTOR_REAR_LEFT),
                                     applied_pwm_pair(MOTOR_FRONT_RIGHT, MOTOR_REAR_RIGHT),
                                     telemetry_seq);
        }
    }
}
