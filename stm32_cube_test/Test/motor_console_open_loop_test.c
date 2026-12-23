/* Exercises the real UART command parser and motor-control transitions. */
#include "main.h"
#include "stm32f4xx_hal.h"
#include "motor_console.h"
#include "motor_control.h"
#include "robot_motion.h"
#include "debug_log.h"
#include "bootloader.h"
#include "system_error.h"

#include "mpu6050.h"
static int imu_valid;
static float yaw, rate;
int mpu6050_ready(void) { return imu_valid; }
float mpu6050_yaw(void) { return yaw; }
float mpu6050_rate(void) { return rate; }

#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

TIM_HandleTypeDef htim1 = {999U, {0}};
TIM_HandleTypeDef htim3 = {999U, {0}};
GPIO_TypeDef mock_gpio;
static uint32_t tick_ms;
static uint32_t sleep_pin;
static int64_t encoder_left_total;
static int64_t encoder_right_total;
static uint8_t *rx_ring;
static uint16_t rx_ring_size;
static uint16_t rx_write;
static char last_log[512];
static int ramp_completed;
static int saw_default_duties;
static DMA_HandleTypeDef rx_dma;
static UART_HandleTypeDef uart = {&rx_dma};

uint32_t HAL_GetTick(void) { return tick_ms; }
int HAL_TIM_PWM_Start(TIM_HandleTypeDef *timer, uint32_t channel)
{
    (void)timer; (void)channel;
    return HAL_OK;
}
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint32_t pin, uint32_t state)
{
    assert(port == GPIOD && pin == GPIO_PIN_5);
    sleep_pin = state;
}
int HAL_UART_Receive_DMA(UART_HandleTypeDef *handle, uint8_t *data,
                         uint16_t length)
{
    assert(handle == &uart);
    rx_ring = data;
    rx_ring_size = length;
    rx_write = 0U;
    rx_dma.counter = length;
    uart.hdmarx = &rx_dma;
    return HAL_OK;
}
int64_t encoder_get_total_counts(motor_id_t motor)
{
    if (motor == MOTOR_REAR_LEFT) return encoder_left_total;
    if (motor == MOTOR_REAR_RIGHT) return encoder_right_total;
    return 0;
}
int32_t encoder_get_delta_counts(motor_id_t motor)
{
    (void)motor;
    return 0;
}
float encoder_get_rpm(motor_id_t motor)
{
    (void)motor;
    return 0.0F;
}
float encoder_get_filtered_rpm(motor_id_t motor)
{
    (void)motor;
    return 0.0F;
}
float encoder_counts_to_rpm(motor_id_t motor, int32_t counts, float dt_s)
{
    (void)motor;
    return ((float)counts * 60.0F) / (2142.0F * dt_s);
}
float encoder_counts_to_speed_mps(motor_id_t motor, int32_t counts, float dt_s)
{
    return encoder_counts_to_rpm(motor, counts, dt_s) * (3.14159265F * 0.065F / 60.0F);
}
float encoder_filter_rpm(motor_id_t motor, float raw_rpm)
{
    static float filtered[4];
    unsigned int index = (unsigned int)motor;
    filtered[index] += 0.20F * (raw_rpm - filtered[index]);
    return filtered[index];
}
float encoder_rpm_to_rad_s(float rpm)
{
    return rpm * (2.0F * 3.14159265F / 60.0F);
}
float encoder_rpm_to_speed_mps(float rpm)
{
    return rpm * (3.14159265F * 0.065F / 60.0F);
}
void system_error_raise(system_error_code_t code) { (void)code; }
void bootloader_request_dfu(void) { assert(0 && "unexpected DFU"); for (;;) {} }
int status_post_debug(debug_log_level_t level, const char *format, ...)
{
    va_list args;
    (void)level;
    va_start(args, format);
    vsnprintf(last_log, sizeof(last_log), format, args);
    va_end(args);
    if (strstr(last_log, "ramp stop complete") != NULL) ramp_completed = 1;
    if (strstr(last_log, "duties: FL=84%, FR=84%, RL=84%, RR=84%") != NULL)
        saw_default_duties = 1;
    return 0;
}

static void step(uint32_t milliseconds)
{
    tick_ms += milliseconds;
    assert(motor_control_update(tick_ms) == MOTOR_CONTROL_OK);
    motor_console_process(tick_ms);
}

static void feed(const char *text)
{
    for (const char *p = text; *p != '\0'; ++p) {
        rx_ring[rx_write++] = (uint8_t)*p;
        rx_dma.counter = (uint16_t)(rx_ring_size - rx_write);
        if (rx_write == rx_ring_size) {
            rx_write = 0U;
            rx_dma.counter = rx_ring_size;
            HAL_UART_RxCpltCallback(&uart);
        }
    }
}

static void send(const char *command)
{
    char line[64];
    snprintf(line, sizeof(line), "%s\r\n", command);
    feed(line);
    step(1U);
}

int main(void)
{
    speed_controller_pair_t speed_controllers;
    assert(robot_forward() == ROBOT_ERROR_NOT_INITIALIZED);
    assert(motor_control_init() == MOTOR_CONTROL_OK);
    assert(robot_forward() == ROBOT_ERROR_NOT_INITIALIZED);
    speed_controller_pair_init(&speed_controllers);
    assert(motor_console_init(NULL) == -1);
    assert(motor_console_init(&uart) == 0);
    motor_console_set_speed_controllers(&speed_controllers);
    step(1U);
    assert(strstr(last_log, "RL total=0, period=0, rpm_x100=0, rpm_ema_x100=0") != NULL);
    assert(strstr(last_log, "rad_s_x1000=0, rad_s_ema_x1000=0") != NULL);
    encoder_left_total = 2496;
    encoder_right_total = 624;
    step(100U);
    assert(strstr(last_log, "RL total=2496, period=2496") != NULL);
    assert(strstr(last_log, "rpm_x100=69916, rpm_ema_x100=13983") != NULL);
    assert(strstr(last_log, "RR total=624, period=624") != NULL);
    send("limit 30");
    assert(motor_control_get_test_pwm_limit() > 0.299F &&
           motor_control_get_test_pwm_limit() < 0.301F);
    send("limit 101");
    assert(motor_control_get_test_pwm_limit() > 0.299F &&
           motor_control_get_test_pwm_limit() < 0.301F);
    send("pi period 20");
    assert(speed_controller_get_period_ms(&speed_controllers) == 20U);
    assert(strstr(last_log, "pi period updated: 20 ms") != NULL);
    send("pi period 9");
    assert(speed_controller_get_period_ms(&speed_controllers) == 20U);
    assert(strstr(last_log, "invalid PI period") != NULL);
    send("p target 100 80");
    assert(speed_controllers.left.target_rpm == 100.0F);
    assert(speed_controllers.right.target_rpm == 80.0F);
    send("p gain 0.0100 0.0200");
    assert(speed_controllers.left.kp == 0.010F);
    assert(speed_controllers.right.kp == 0.020F);
    send("pi gain 0.00050 0.00075");
    assert(speed_controllers.left.ki == 0.00050F);
    assert(speed_controllers.right.ki == 0.00075F);
    send("pi gain");
    assert(strstr(last_log, "pi gain: L_x100000=50,R_x100000=75") != NULL);
    send("pi gain 0.02000 0.00075");
    assert(speed_controllers.left.ki == 0.00050F);
    send("p on");
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    assert(speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_LEFT, 0.0F) == 0);
    assert(speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_RIGHT, 0.0F) == 0);
    assert(speed_controller_update_pi(&speed_controllers, 0.02F, 0.30F) == 0);
    step(100U);  /* PI command becomes the motor target in the console. */
    step(100U);  /* motor_control then applies the normal ramp and PWM cap. */
    assert(htim1.compare[TIM_CHANNEL_1] > 0U);  /* FL follows left-side PI */
    assert(htim1.compare[TIM_CHANNEL_3] > 0U);  /* FR follows right-side PI */
    send("p off");
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("start left");
    assert(strstr(last_log, "encoder rear: RL total=") != NULL);
    assert(strstr(last_log, "RR total=") != NULL);
    send("stop");
    send("start right");
    assert(strstr(last_log, "encoder rear: RL total=") != NULL);
    assert(strstr(last_log, "RR total=") != NULL);
    send("stop");
    send("start group left");
    assert(sleep_pin == GPIO_PIN_SET);
    send("stop");
    send("forward");
    assert(sleep_pin == GPIO_PIN_SET);
    for (int i = 0; i < 8; ++i) step(50U);
    assert(htim1.compare[TIM_CHANNEL_3] <= 300U);
    assert(htim1.compare[TIM_CHANNEL_4] <= 300U);
    send("reverse");
    /* Switching mode does not clear PWM instantly; the ramp goes through zero. */
    assert(htim1.compare[TIM_CHANNEL_3] > 0U);
    step(50U);
    assert(htim1.compare[TIM_CHANNEL_3] < 300U);
    send("ramp stop");
    for (int i = 0; i < 15 && !ramp_completed; ++i) step(50U);
    assert(ramp_completed && motor_control_is_idle());
    assert(sleep_pin == GPIO_PIN_SET);
    send("brake");
    assert(htim1.compare[TIM_CHANNEL_3] == 1000U);
    assert(htim3.compare[TIM_CHANNEL_3] == 1000U);
    assert(strstr(last_log, "command accepted: brake") != NULL);
    step(150U);
    assert(strstr(last_log, "encoder rear:") != NULL);
    send("coast");
    assert(htim1.compare[TIM_CHANNEL_3] == 0U);
    assert(htim3.compare[TIM_CHANNEL_3] == 0U);
    assert(strstr(last_log, "command accepted: coast") != NULL);
    step(150U);
    assert(strstr(last_log, "encoder rear:") != NULL);
    send("stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("limit 100");
    assert(motor_control_get_test_pwm_limit() == 1.0F);

    /* A command may be split across polls or the end of the circular buffer. */
    feed("limit ");
    step(1U);
    assert(motor_control_get_test_pwm_limit() == 1.0F);
    feed("25\r\n");
    step(1U);
    assert(motor_control_get_test_pwm_limit() == 0.25F);
    while (rx_write != rx_ring_size - 4U) {
        feed("\n");
        step(1U);
    }
    send("limit 30");
    assert(motor_control_get_test_pwm_limit() > 0.299F &&
           motor_control_get_test_pwm_limit() < 0.301F);

    /* Discard an overwritten window, then accept the next complete command. */
    for (unsigned int i = 0U; i < rx_ring_size + 1U; ++i) feed("x");
    step(1U);
    send("limit 20");
    assert(motor_control_get_test_pwm_limit() > 0.199F &&
           motor_control_get_test_pwm_limit() < 0.201F);

    /* Public robot-motion API uses the same state machine as UART commands. */
    assert(robot_forward() == ROBOT_OK);
    assert(sleep_pin == GPIO_PIN_SET);
    step(50U);
    assert(robot_rotate_left() == ROBOT_OK);
    step(50U);
    assert(robot_stop() == ROBOT_OK);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("duty");
    assert(saw_default_duties);

    /* The square route stops at each corner and repeats after side four. */
    send("route square 50");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route square 100");
    assert(sleep_pin == GPIO_PIN_SET);
    send("limit");
    send("pi period");
    send("p");
    send("pi gain");
    assert(sleep_pin == GPIO_PIN_SET); /* GUI's read-only queries keep the route running. */
    send("uart noise");
    assert(sleep_pin == GPIO_PIN_SET); /* Unknown bytes cannot cancel the route. */
    send("route status");
    assert(strstr(last_log, "square forward") != NULL);
    for (int side = 0; side < 4; ++side)
    {
        for (int tick = 0; tick < 50; ++tick) step(100U);
        assert(sleep_pin == GPIO_PIN_RESET); /* stopped before turn */
        step(500U);
        assert(sleep_pin == GPIO_PIN_SET);   /* rotate right */
        step(100U);
        assert(sleep_pin == GPIO_PIN_RESET); /* stopped before next side */
        step(500U);
        assert(sleep_pin == GPIO_PIN_SET);   /* next forward, even after side 4 */
    }
    send("route status");
    assert(strstr(last_log, "side=1/4") != NULL);
    send("route stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route square 100");
    assert(sleep_pin == GPIO_PIN_SET);
    assert(motor_control_stop_all() == MOTOR_CONTROL_OK);
    motor_console_process(tick_ms);
    step(100U);
    send("route status");
    assert(strstr(last_log, "route status: idle") != NULL);
    assert(strstr(last_log, "route aborted: motor disabled") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route square 100");
    send("stop");
    send("route status");
    assert(strstr(last_log, "route cancelled by manual command") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("rotate left 60");
    assert(sleep_pin == GPIO_PIN_RESET);
    imu_valid = 1;
    yaw = 130;
    send("rotate left 60");
    for (int i = 0; i < 40; ++i) step(10U);
    assert(sleep_pin == GPIO_PIN_SET);
    yaw = 190;
    rate = 12;
    step(10U);
    step(180U);
    assert(sleep_pin == GPIO_PIN_SET);
    rate = 0;
    step(10U);
    step(160U);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("rotate right 90");
    yaw = 100;
    step(10U);
    step(160U);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("rotate right 60");
    yaw += 7;
    step(10U);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("rotate left 90");
    imu_valid = 0;
    step(10U);
    assert(sleep_pin == GPIO_PIN_RESET);
    imu_valid = 1;
    send("route square");
    for (int i = 0; i < 49; ++i) step(100U);
    assert(sleep_pin == GPIO_PIN_SET);
    step(100U);
    assert(sleep_pin == GPIO_PIN_RESET);
    step(500U);
    step(20U);
    for (int i = 0; i < 40; ++i) step(10U);
    assert(sleep_pin == GPIO_PIN_SET);
    yaw -= 90;
    step(10U);
    step(160U);
    assert(sleep_pin == GPIO_PIN_RESET);
    step(500U);
    assert(sleep_pin == GPIO_PIN_SET);
    send("stop");
    puts("motor_console open-loop and measured turn checks passed");
    return 0;
}
