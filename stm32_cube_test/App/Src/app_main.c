#include "app_main.h"
#include "encoder.h"
#include "motor_control.h"
#include "debug_log.h"
#include "system_error.h"
#include "main.h"

#define CONTROL_PERIOD_MS 10U
#define ENCODER_REPORT_PERIOD_MS 500U
static uint32_t previous_sample_ms;

void app_init(void)
{
    if (motor_control_init() != 0)
    {
        system_error_raise(SYSTEM_ERROR_MOTOR_INIT);
        Error_Handler();
    }
    if (encoder_init() != 0)
    {
        system_error_raise(SYSTEM_ERROR_ENCODER_INIT);
        Error_Handler();
    }
    previous_sample_ms = HAL_GetTick();
    (void)DEBUG_LOG_INFO("application initialized; PWM outputs are disabled");
}

void app_step(void)
{
    uint32_t now_ms = HAL_GetTick();
    motor_control_update(now_ms);
    uint32_t elapsed_ms = (uint32_t)(now_ms - previous_sample_ms);
    if (elapsed_ms >= CONTROL_PERIOD_MS)
    {
        previous_sample_ms = now_ms;
        encoder_update((float)elapsed_ms * 0.001F);
    }

    /*
     * THU 1 MOTOR - DANG BAT cho MOTOR_REAR_LEFT.
     * Moi lan reset MCU, phep thu chay mot lan trong WHEEL_TEST_RUN_MS roi dung.
     * Sau khi test xong, comment lai khoi nay va build/nap firmware dung yen.
     *
     * WHEEL_TEST_MODE: 1 = mot banh, 2 = hai banh, 4 = bon banh.
     * WHEEL_TEST_MOTOR: chon banh khi MODE = 1.
     * WHEEL_TEST_PAIR_LEFT: 1 = cap trai, 0 = cap phai khi MODE = 2.
     */
    #define WHEEL_TEST_MODE       1
    #define WHEEL_TEST_MOTOR      MOTOR_REAR_LEFT
    #define WHEEL_TEST_PAIR_LEFT  1
    #define WHEEL_TEST_DUTY       0.80F
    #define WHEEL_TEST_RUN_MS     15000U

    static uint8_t wheel_test_state = 0U;  // 0: chua chay, 1: dang chay, 2: xong
    static uint32_t wheel_test_started_ms = 0U;
    static uint32_t encoder_report_ms = 0U;

    if (wheel_test_state == 0U)
    {
        motor_control_enable();
        wheel_test_started_ms = now_ms;
        encoder_report_ms = now_ms;
        wheel_test_state = 1U;
        (void)DEBUG_LOG_INFO("encoder test started: MOTOR_REAR_LEFT");
    }

    if (wheel_test_state == 1U)
    {
        if ((uint32_t)(now_ms - wheel_test_started_ms) >= WHEEL_TEST_RUN_MS)
        {
            motor_control_stop_all();
            wheel_test_state = 2U;
            (void)DEBUG_LOG_INFO("encoder test done: total=%ld",
                                 (long)encoder_get_total_counts(MOTOR_REAR_LEFT));
        }
        else
        {
            // Gui lai lenh moi vong lap de khong vuot watchdog 250 ms.
    #if WHEEL_TEST_MODE == 1
            motor_control_set_normalized(WHEEL_TEST_MOTOR, WHEEL_TEST_DUTY);
    #elif WHEEL_TEST_MODE == 2
    #if WHEEL_TEST_PAIR_LEFT == 1
            motor_control_set_normalized(MOTOR_FRONT_LEFT, WHEEL_TEST_DUTY);
            motor_control_set_normalized(MOTOR_REAR_LEFT, WHEEL_TEST_DUTY);
    #else
            motor_control_set_normalized(MOTOR_FRONT_RIGHT, WHEEL_TEST_DUTY);
            motor_control_set_normalized(MOTOR_REAR_RIGHT, WHEEL_TEST_DUTY);
    #endif
    #elif WHEEL_TEST_MODE == 4
            motor_control_set_normalized(MOTOR_FRONT_LEFT, WHEEL_TEST_DUTY);
            motor_control_set_normalized(MOTOR_REAR_LEFT, WHEEL_TEST_DUTY);
            motor_control_set_normalized(MOTOR_FRONT_RIGHT, WHEEL_TEST_DUTY);
            motor_control_set_normalized(MOTOR_REAR_RIGHT, WHEEL_TEST_DUTY);
    #else
    #error "WHEEL_TEST_MODE must be 1, 2, or 4"
    #endif

            if ((uint32_t)(now_ms - encoder_report_ms) >= ENCODER_REPORT_PERIOD_MS)
            {
                encoder_report_ms = now_ms;
                (void)DEBUG_LOG_INFO("encoder RL: total=%ld, delta=%ld",
                                     (long)encoder_get_total_counts(MOTOR_REAR_LEFT),
                                     (long)encoder_get_delta_counts(MOTOR_REAR_LEFT));
            }
        }
    }
}
