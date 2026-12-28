/* Exercises the real UART command parser and motor-control transitions. */
#include "main.h"
#include "stm32f4xx_hal.h"
#include "motor_console.h"
#include "motor_control.h"
#include "robot_motion.h"
#include "debug_log.h"
#include "system_error.h"

#include <assert.h>
#include <math.h>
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
static char last_route_log[512];
static char last_message[512];  /* last log that is not the 10 Hz encoder report */
static int ramp_completed;
static UART_HandleTypeDef uart;
static DMA_HandleTypeDef rx_dma;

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
static unsigned imu_status_prints;
static int imu_stream = -1;
void mpu6050_print_status(void) { ++imu_status_prints; }
void mpu6050_set_stream(int enabled) { imu_stream = enabled; }
int status_post_debug(debug_log_level_t level, const char *format, ...)
{
    va_list args;
    (void)level;
    va_start(args, format);
    vsnprintf(last_log, sizeof(last_log), format, args);
    va_end(args);
    if (strncmp(last_log, "route ", 6U) == 0)
        snprintf(last_route_log, sizeof(last_route_log), "%s", last_log);
    if (strstr(last_log, "ramp stop complete") != NULL) ramp_completed = 1;
    if (strncmp(last_log, "encoder rear", 12U) != 0)
        memcpy(last_message, last_log, sizeof(last_message));
    return 0;
}

static void step(uint32_t milliseconds)
{
    tick_ms += milliseconds;
    assert(motor_control_update(tick_ms) == MOTOR_CONTROL_OK);
    motor_console_process(tick_ms);
}

static void advance_route(uint32_t milliseconds)
{
    while (milliseconds > 0U)
    {
        uint32_t delta = milliseconds > 10U ? 10U : milliseconds;
        step(delta);
        milliseconds -= delta;
    }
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

/* Small steps: the motor layer expects a fresh command every 250 ms. */
static void run_for(uint32_t milliseconds)
{
    for (uint32_t elapsed = 0U; elapsed < milliseconds; elapsed += 10U) step(10U);
}

static void assert_targets(speed_controller_pair_t *pair, float left, float right)
{
    assert(pair->left.target_rpm == left);
    assert(pair->right.target_rpm == right);
}

int main(void)
{
    speed_controller_pair_t speed_controllers;
    assert(robot_forward() == ROBOT_ERROR_NOT_INITIALIZED);
    assert(motor_control_init() == MOTOR_CONTROL_OK);
    assert(robot_forward() == ROBOT_ERROR_NOT_INITIALIZED);
    speed_controller_pair_init(&speed_controllers);
    motor_console_init(&uart);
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
    send("p on");
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    assert(speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_LEFT, 0.0F) == 0);
    assert(speed_controller_set_feedback(&speed_controllers, SPEED_SIDE_RIGHT, 0.0F) == 0);
    assert(speed_controller_update_p(&speed_controllers) == 0);
    step(100U);  /* P command becomes the motor target in the console. */
    step(100U);  /* motor_control then applies the normal ramp and PWM cap. */
    assert(htim1.compare[TIM_CHANNEL_1] > 0U);  /* FL follows left-side P */
    assert(htim1.compare[TIM_CHANNEL_3] > 0U);  /* FR follows right-side P */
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

    /* An over-long line is dropped whole: its tail must not run as a command.
     * TX echoed into RX used to turn the end of the help text into "p off". */
    send("p on");
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    feed("0123456789012345678901234567890x");  /* fills the 32-byte buffer */
    send("p off");
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    send("p off");                              /* the next line works again */
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    /* An unknown command gets one short reply, not the help text. */
    send("bogus");
    assert(strstr(last_message, "unknown command; type help") != NULL);

    send("limit 100");
    send("route box 50");
    assert(strstr(last_route_log, "route box rejected") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route box 1000");
    assert(strstr(last_route_log, "route box started") != NULL);
    assert(sleep_pin == GPIO_PIN_SET);
    send("p off");
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(sleep_pin == GPIO_PIN_SET);
    send("route status");
    assert(strstr(last_route_log, "box forward, side=1/4") != NULL);
    send("uart noise");
    assert(sleep_pin == GPIO_PIN_SET);
    for (int side = 0; side < 4; ++side)
    {
        advance_route(500U);
        assert(htim1.compare[TIM_CHANNEL_1] == 900U);
        assert(htim1.compare[TIM_CHANNEL_3] == 900U);
        advance_route(9500U);
        assert(sleep_pin == GPIO_PIN_SET);
        assert(motor_control_is_idle());
        assert(strstr(last_route_log, "complete; stopped") != NULL);
        advance_route(500U);
        assert(sleep_pin == GPIO_PIN_SET);
        assert(strstr(last_route_log, "rotate right") != NULL);
        advance_route(500U);
        assert(htim1.compare[TIM_CHANNEL_1] == 900U);
        assert(htim1.compare[TIM_CHANNEL_2] == 900U);
        assert(htim3.compare[TIM_CHANNEL_3] == 900U);
        assert(htim3.compare[TIM_CHANNEL_4] == 900U);
        advance_route(500U);
        assert(sleep_pin == GPIO_PIN_SET);
        assert(motor_control_is_idle());
        advance_route(500U);
        assert(sleep_pin == GPIO_PIN_SET);
    }
    send("route status");
    assert(strstr(last_route_log, "box forward, side=1/4") != NULL);
    send("route stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route status");
    assert(strstr(last_route_log, "route status: idle") != NULL);

    send("route box 100");
    send("limit");
    const char * const blocked_during_square[] = {
        "start", "start left", "start right", "start front left", "start front right",
        "start group left", "start group right", "start all", "forward", "reverse",
        "turn left", "turn right", "rotate left", "rotate right", "ramp stop", "coast",
        "brake", "p on", "duty rl 10", "limit 10", "pi period 20", "p target 80 80",
        "p gain 0.010 0.010", "route demo", "route box 500", "route square loop", "route tour"
    };
    for (unsigned int i = 0U; i < sizeof(blocked_during_square) / sizeof(blocked_during_square[0]); ++i)
    {
        send(blocked_during_square[i]);
        assert(sleep_pin == GPIO_PIN_SET);
        send("route status");
        assert(strstr(last_route_log, "box forward, side=1/4, turn=100 ms") != NULL);
    }
    assert(motor_control_get_test_pwm_limit() == 1.0F);
    advance_route(500U);
    assert(htim1.compare[TIM_CHANNEL_2] == 900U);
    send("stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route status");
    assert(strstr(last_route_log, "idle, last=route stopped by command") != NULL);

    send("route box 100");
    assert(robot_stop() == ROBOT_OK);
    send("route status");
    assert(strstr(last_route_log, "idle, last=route stopped by motor stop request") != NULL);
    assert(strstr(last_route_log, "command=") == NULL);

    send("route box 100");
    advance_route(10000U);
    assert(motor_control_is_idle());
    send("p off");
    send("route status");
    assert(strstr(last_route_log, "box stop before right turn") != NULL);
    assert(motor_control_stop_all() == MOTOR_CONTROL_OK);
    motor_console_process(tick_ms);
    send("route status");
    assert(strstr(last_route_log, "route status: idle") != NULL);
    assert(strstr(last_route_log, "motor disabled") != NULL);

    send("route box 100");
    assert(sleep_pin == GPIO_PIN_SET);
    assert(motor_control_stop_all() == MOTOR_CONTROL_OK);
    motor_console_process(tick_ms);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route status");
    assert(strstr(last_route_log, "route status: idle") != NULL);
    assert(strstr(last_route_log, "motor disabled") != NULL);
    send("limit 20");

    /* Public robot-motion API uses the same state machine as UART commands. */
    assert(robot_forward() == ROBOT_OK);
    assert(sleep_pin == GPIO_PIN_SET);
    step(50U);
    assert(robot_rotate_left() == ROBOT_OK);
    step(50U);
    assert(robot_stop() == ROBOT_OK);
    assert(sleep_pin == GPIO_PIN_RESET);
    /* The new rear-speed API validates the pair before changing either side. */
    robot_rear_speed_status_t speed_status;
    assert(robot_set_rear_speed_targets(0.0F, 0.0F) == ROBOT_OK);
    assert(robot_enable_rear_speed_control() == ROBOT_ERROR_INVALID_STATE);
    assert(robot_set_rear_speed_targets(120.0F, 501.0F) == ROBOT_ERROR_INVALID_ARGUMENT);
    assert(robot_get_rear_speed_status(&speed_status) == ROBOT_OK);
    assert(speed_status.left_target_rpm == 0.0F && speed_status.right_target_rpm == 0.0F);
    assert(robot_set_rear_speed_targets(120.0F, -80.0F) == ROBOT_OK);
    assert(robot_enable_rear_speed_control() == ROBOT_OK);
    assert(robot_get_rear_speed_status(&speed_status) == ROBOT_OK);
    assert(speed_status.enabled == 1U);
    assert(speed_status.left_target_rpm == 120.0F && speed_status.right_target_rpm == -80.0F);
    assert(speed_status.pwm_limit_percent == 20U);
    assert(robot_disable_rear_speed_control() == ROBOT_OK);
    assert(sleep_pin == GPIO_PIN_RESET);
    /* UART 0x73 path: one Kp for both sides, range checked, log matches "p gain". */
    assert(robot_set_rear_speed_kp(0.0F) == ROBOT_ERROR_INVALID_ARGUMENT);
    assert(robot_set_rear_speed_kp(0.0501F) == ROBOT_ERROR_INVALID_ARGUMENT);
    assert(robot_set_rear_speed_kp(0.025F) == ROBOT_OK);
    assert(speed_controllers.left.kp == 0.025F && speed_controllers.right.kp == 0.025F);
    assert(strstr(last_log, "p gain updated: L_x10000=250,R_x10000=250") != NULL);
    /* Onboard P route: runs without further console input, ends by itself. */
    send("route show");
    assert(strstr(last_message, "mode=open, duty=100 %, tduty=100 %, speed=150 rpm, "
                                "turn=200 rpm, inner=20 %, fwd=5000 ms, turnms=800 ms, "
                                "back=1600 ms, pause=400 ms") != NULL);
    send("route set mode x");
    assert(strstr(last_message, "invalid route setting") != NULL);
    send("route set duty 0");
    assert(strstr(last_message, "invalid route setting") != NULL);
    send("route set inner -101");
    assert(strstr(last_message, "invalid route inner") != NULL);
    send("route set inner x");
    assert(strstr(last_message, "invalid route inner") != NULL);
    send("route set fwd 50");
    assert(strstr(last_message, "invalid route setting") != NULL);
    send("route set speed 501");
    assert(strstr(last_message, "invalid route setting") != NULL);
    send("route set fwd 1000");
    send("route set turnms 300");
    send("route set back 600");
    send("route set pause 100");
    assert(strstr(last_message, "fwd=1000 ms, turnms=300 ms, back=600 ms, pause=100 ms") != NULL);

    /* Open loop (default): fixed duty, a pause really stops, no speed controller. */
    send("route set duty 60");
    send("route set tduty 90");
    send("route zigzag loop");
    assert(strstr(last_message, "tour step 1/8 (pass 1): forward L=60 R=60 % duty, 1000 ms") != NULL);
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(sleep_pin == GPIO_PIN_SET);
    send("route status");
    assert(strstr(last_message, "route status: tour step 1/8 (pass 1): forward") != NULL);
    run_for(1000U);
    assert(strstr(last_message, "tour step 2/8 (pass 1): pause L=0 R=0 % duty, 100 ms") != NULL);
    run_for(100U);
    assert(strstr(last_message, "tour step 3/8 (pass 1): left 90 L=18 R=90 % duty, 300 ms") != NULL);
    run_for(300U + 100U + 1000U + 100U);
    assert(strstr(last_message, "tour step 7/8 (pass 1): right 90 L=90 R=18 % duty") != NULL);
    run_for(300U + 100U);
    assert(strstr(last_message, "tour step 1/8 (pass 2): forward L=60 R=60 % duty, 1000 ms") != NULL);
    assert(sleep_pin == GPIO_PIN_SET);
    send("limit 50");                       /* noise is ignored in open loop too */
    assert(strstr(last_message, "line ignored during route tour") != NULL);
    send("stop");
    assert(strstr(last_message, "route tour stopped by command") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);
    send("limit 20");                       /* restore the cap the later checks expect */
    send("route square");                   /* one open-loop pass ends with the driver off */
    run_for(1000U + 100U + 300U + 100U);
    assert(strstr(last_message, "route tour complete") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);

    send("route set mode p");               /* the rest checks the P speed-controlled route */
    send("route tour");
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    assert_targets(&speed_controllers, 150.0F, 150.0F);
    assert(strstr(last_message, "tour step 1/11 (pass 1): forward 1/3 L=150 R=150 rpm, 1000 ms") != NULL);
    send("limit 50");                       /* GUI sync or RX noise must not end the tour */
    assert(strstr(last_message, "line ignored during route tour") != NULL);
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    run_for(1000U);
    assert_targets(&speed_controllers, 0.0F, 0.0F);          /* pause */
    run_for(100U);
    assert_targets(&speed_controllers, 40.0F, 200.0F);       /* left 90, arc */
    run_for(300U + 100U);
    assert_targets(&speed_controllers, 150.0F, 150.0F);      /* forward 2/3 */
    run_for(1000U + 100U);
    assert_targets(&speed_controllers, 200.0F, 40.0F);       /* right 90, arc */
    run_for(300U + 100U + 1000U + 100U);
    assert_targets(&speed_controllers, 40.0F, 200.0F);       /* rotate 180, arc */
    assert(strstr(last_message, "tour step 11/11 (pass 1): rotate 180") != NULL);
    run_for(600U);
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(strstr(last_message, "route tour complete") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);

    send("route set inner -100");             /* spin in place */
    assert(strstr(last_message, "inner=-100 %") != NULL);
    send("route tour loop");
    run_for(1000U + 100U);
    assert_targets(&speed_controllers, -200.0F, 200.0F);     /* left 90, spin */
    run_for(300U + 100U + 1000U + 100U + 300U + 100U + 1000U + 100U + 600U + 100U);
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    assert(strstr(last_message, "tour step 1/12 (pass 2): forward 1/3") != NULL);
    assert_targets(&speed_controllers, 150.0F, 150.0F);
    send("route status");
    assert(strstr(last_message, "route status: tour step 1/12 (pass 2)") != NULL);
    send("stop");
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(strstr(last_message, "route tour stopped by command") != NULL);
    assert(sleep_pin == GPIO_PIN_RESET);
    run_for(100U);
    assert(speed_controller_is_enabled(&speed_controllers) == 0);

    /* Square: forward, pause, left 90, pause, again and again. */
    send("route set inner 20");
    send("route square loop");
    assert(strstr(last_message, "tour step 1/4 (pass 1): forward L=150 R=150 rpm, 1000 ms") != NULL);
    run_for(1000U);
    assert_targets(&speed_controllers, 0.0F, 0.0F);
    run_for(100U);
    assert_targets(&speed_controllers, 40.0F, 200.0F);
    run_for(300U + 100U);
    assert(strstr(last_message, "tour step 1/4 (pass 2): forward") != NULL);
    assert_targets(&speed_controllers, 150.0F, 150.0F);
    run_for(4U * (1000U + 100U + 300U + 100U));
    assert(strstr(last_message, "(pass 6)") != NULL);
    assert(speed_controller_is_enabled(&speed_controllers) == 1);
    send("route stop");
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    send("route square");                      /* one pass: forward, pause, left, pause */
    run_for(1000U + 100U + 300U + 100U);
    assert(speed_controller_is_enabled(&speed_controllers) == 0);
    assert(strstr(last_message, "route tour complete") != NULL);

    /* A STOP from elsewhere (Pi, failsafe) ends the tour too. */
    send("route tour");
    assert(robot_stop() == ROBOT_OK);
    step(10U);
    assert(strstr(last_message, "route tour ended") != NULL);
    send("route status");
    assert(strstr(last_message, "route status: idle") != NULL);

    /* Pi duties: applied per wheel, ramped, capped, and dropped by STOP. */
    send("limit 100");
    send("duty fl 84"); send("duty fr 84"); send("duty rl 84"); send("duty rr 84");
    assert(robot_set_wheel_duty_percent(4U, 50U) == ROBOT_ERROR_INVALID_ARGUMENT);
    assert(robot_set_wheel_duty_percent(0U, 101U) == ROBOT_ERROR_INVALID_ARGUMENT);
    for (uint8_t wheel = 0U; wheel < 4U; ++wheel)
        assert(robot_set_wheel_duty_percent(wheel, 90U) == ROBOT_OK);
    assert(robot_rotate_left() == ROBOT_OK);
    step(100U);
    assert(motor_control_get_applied(MOTOR_FRONT_RIGHT) > 0.19F &&
           motor_control_get_applied(MOTOR_FRONT_RIGHT) < 0.21F);
    advance_route(600U);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_LEFT) + 0.90F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_REAR_LEFT) + 0.90F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_RIGHT) - 0.90F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_REAR_RIGHT) - 0.90F) < 0.001F);
    send("limit 50");
    step(10U);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_RIGHT) - 0.50F) < 0.001F);
    send("limit 100");
    assert(robot_stop() == ROBOT_OK);
    assert(motor_control_get_applied(MOTOR_FRONT_RIGHT) == 0.0F);
    assert(robot_reverse() == ROBOT_OK);
    advance_route(1000U);
    assert(fabsf(motor_control_get_applied(MOTOR_REAR_LEFT) + 0.84F) < 0.001F);
    assert(robot_stop() == ROBOT_OK);
    /* A local command takes over from the Pi duties; the square route too. */
    assert(robot_set_wheel_duty_percent(0U, 30U) == ROBOT_OK);
    send("forward");
    advance_route(1000U);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_LEFT) - 0.84F) < 0.001F);
    assert(robot_stop() == ROBOT_OK);
    assert(robot_set_wheel_duty_percent(0U, 30U) == ROBOT_OK);
    send("route box 1000");
    advance_route(1000U);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_LEFT) - 0.84F) < 0.001F);
    send("route stop");
    /* The two square routes keep separate names and never overlap. */
    send("route square loop");
    assert(motor_console_square_active() == 0);
    send("route box 500");
    assert(motor_console_square_active() != 0);
    assert(strstr(last_route_log, "route box started") != NULL);
    send("route square loop");
    assert(strstr(last_message, "box route active; command ignored") != NULL);
    send("route status");
    assert(strstr(last_route_log, "route status: box forward") != NULL);
    send("route stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("route square 500");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("imu");
    assert(imu_status_prints == 1U);
    send("IMU ON");
    assert(imu_stream == 1);
    send("imu off");
    assert(imu_stream == 0);
    send("enc off");
    assert(strstr(last_log, "encoder log off") != NULL);
    step(300U);
    assert(strstr(last_log, "encoder rear:") == NULL);   /* muted */
    send("ENC ON");
    assert(strstr(last_log, "encoder log on") != NULL);
    step(300U);
    assert(strstr(last_log, "encoder rear: RL total=") != NULL);
    puts("motor_console open-loop checks passed");
    return 0;
}
