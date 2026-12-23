#include "app_main.h"
#include "encoder.h"
#include "motor_control.h"
#include "motor_console.h"
#include "speed_controller.h"
#include "debug_log.h"
#include "system_error.h"
#include "main.h"
#include "tof_manager.h"
#include "mpu6050.h"

#define CONTROL_PERIOD_MS 10U
static uint32_t previous_sample_ms;
static speed_controller_pair_t speed_controllers;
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

    /* With the calibrated forward direction, TIM4 counts decrease on REAR_RIGHT. */
    encoder_set_inverted(MOTOR_REAR_RIGHT, 1);

    /* The PI speed loop remains disarmed until an explicit UART/GUI command. */
    speed_controller_pair_init(&speed_controllers);

    previous_sample_ms = HAL_GetTick();
    speed_controller_start(&speed_controllers, previous_sample_ms);
    if (motor_console_init(&huart1) != 0)
    {
        system_error_raise(SYSTEM_ERROR_MOTOR_INIT);
        (void)DEBUG_LOG_ERROR("USART1 RX DMA init failed; motors disabled");
        Error_Handler();
    }
    motor_console_set_speed_controllers(&speed_controllers);
    tof_manager_init();
    mpu6050_init();
    (void)DEBUG_LOG_INFO("application initialized; PWM outputs are disabled");
}

void app_step(void)
{
    uint32_t now_ms = HAL_GetTick();
    tof_manager_update();
    motor_control_result_t motor_result = motor_control_update(now_ms);
    if (motor_result != MOTOR_CONTROL_OK)
    {
        (void)DEBUG_LOG_WARNING("motor update failed: %s",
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
        if (speed_controller_update_pi(
            &speed_controllers,
            (float)speed_controller_get_period_ms(&speed_controllers) * 0.001F,
            motor_control_get_test_pwm_limit()) != 0)
        {
            speed_controller_set_enabled(&speed_controllers, 0);
            (void)motor_control_stop_all();
            (void)DEBUG_LOG_ERROR("PI update failed; motors stopped");
        }
    }

    mpu6050_update();
    motor_console_process(HAL_GetTick());
}
