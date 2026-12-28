#include "motor_console.h"

#include "status.h"
#include "encoder.h"
#include "motor_control.h"
#include "mpu6050.h"
#include "robot_motion.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define MOTOR_CONSOLE_LINE_SIZE       32U
#define MOTOR_CONSOLE_RX_RING_SIZE    2048U
#define MOTOR_CONSOLE_RX_PER_STEP     64U
#define MOTOR_CONSOLE_REPORT_PERIOD_MS 100U
#define MOTOR_CONSOLE_TURN_INNER_SCALE  0.80F

/* Open-loop demo route timings. Calibrate the two turn values on the floor. */
#define AUTO_ROUTE_FORWARD_MS        4000U
#define AUTO_ROUTE_TURN_LEFT_MS      1000U
#define AUTO_ROUTE_TURN_RIGHT_MS     1000U
#define AUTO_ROUTE_ROTATE_180_MS     2000U
#define AUTO_ROUTE_FINAL_FORWARD_MS  4000U

#define SQUARE_ROUTE_FORWARD_MS      10000U
#define SQUARE_ROUTE_PAUSE_MS        500U
#define SQUARE_ROUTE_MIN_TURN_MS     100U
#define SQUARE_ROUTE_MAX_TURN_MS     5000U
#define SQUARE_ROUTE_TURN_DUTY       0.90F

/* User-chosen default duty, same as DEFAULT_PWM on the Pi (drive_config.py). */
#define MOTOR_CONSOLE_DUTY_FRONT_LEFT   0.90F
#define MOTOR_CONSOLE_DUTY_FRONT_RIGHT  0.90F
#define MOTOR_CONSOLE_DUTY_REAR_LEFT    0.90F
#define MOTOR_CONSOLE_DUTY_REAR_RIGHT   0.90F

typedef enum
{
    MOTOR_CONSOLE_STOPPED = 0,
    MOTOR_CONSOLE_REAR_BOTH,
    MOTOR_CONSOLE_REAR_LEFT,
    MOTOR_CONSOLE_REAR_RIGHT,
    MOTOR_CONSOLE_FRONT_LEFT,
    MOTOR_CONSOLE_FRONT_RIGHT,
    MOTOR_CONSOLE_GROUP_LEFT,
    MOTOR_CONSOLE_GROUP_RIGHT,
    MOTOR_CONSOLE_ALL_FORWARD,
    MOTOR_CONSOLE_ALL_REVERSE,
    MOTOR_CONSOLE_TURN_LEFT,
    MOTOR_CONSOLE_TURN_RIGHT,
    MOTOR_CONSOLE_ROTATE_LEFT,
    MOTOR_CONSOLE_ROTATE_RIGHT,
    MOTOR_CONSOLE_P_CONTROL,
    MOTOR_CONSOLE_RAMP_STOP,
    MOTOR_CONSOLE_COAST,
    MOTOR_CONSOLE_BRAKE,
    MOTOR_CONSOLE_TOUR_OPEN      /* onboard route, fixed duty per side (no encoder) */
} motor_console_mode_t;

typedef enum
{
    AUTO_ROUTE_IDLE = 0,
    AUTO_ROUTE_FORWARD_1,
    AUTO_ROUTE_TURN_LEFT,
    AUTO_ROUTE_FORWARD_2,
    AUTO_ROUTE_TURN_RIGHT,
    AUTO_ROUTE_FORWARD_3,
    AUTO_ROUTE_ROTATE_180,
    AUTO_ROUTE_FINAL_FORWARD,
    AUTO_ROUTE_SQUARE_FORWARD,
    AUTO_ROUTE_SQUARE_PAUSE_TURN,
    AUTO_ROUTE_SQUARE_ROTATE_RIGHT,
    AUTO_ROUTE_SQUARE_PAUSE_FORWARD
} auto_route_step_t;

static UART_HandleTypeDef *console_uart;
static uint8_t console_rx_ring[MOTOR_CONSOLE_RX_RING_SIZE];
static volatile uint32_t console_rx_laps;
static uint32_t console_rx_consumed;
static speed_controller_pair_t *console_speed_controllers;
static motor_console_mode_t console_mode;
static char console_line[MOTOR_CONSOLE_LINE_SIZE];
/* Set by an over-long line: drop the rest of it, so its tail never runs as a command. */
static uint8_t console_line_overflow;
static uint32_t console_line_length;
static uint32_t next_report_ms;
static uint8_t encoder_log_enabled = 1U;  /* `enc off` mutes only the USART1 line */
static uint32_t previous_report_ms;
static int64_t previous_left_total;
static int64_t previous_right_total;
static float duty_front_left;
static float duty_front_right;
static float duty_rear_left;
static float duty_rear_right;
/* Duties set by the Pi over USART3; a wheel uses its entry while its bit is set. */
static float pi_duty[MOTOR_COUNT];
static uint8_t pi_duty_mask;
static auto_route_step_t auto_route_step;
static uint32_t auto_route_deadline_ms;
static uint32_t square_route_turn_ms;
static uint8_t square_route_side;
static const char *last_route_stop_reason;
static const char *last_route_override_command;

/*
 * "route tour": a speed-controlled onboard route that keeps running after the
 * console cable is removed. forward, left 90, forward, right 90, forward,
 * rotate 180, with a zero-speed pause between moves. Turns are timed, so
 * calibrate turnms/back on the floor. Settings live until reset.
 */
#define TOUR_MAX_STEPS 12U
typedef struct
{
    float left_rpm;
    float right_rpm;
    uint32_t duration_ms;
    const char *name;
} tour_step_t;

static tour_step_t tour_steps[TOUR_MAX_STEPS];
static uint8_t tour_length;
static uint8_t tour_index;
static uint8_t tour_active;
static uint8_t tour_loop;
/* Route shapes. tour: forward, left, forward, right, forward, rotate 180.
 * square: forward, left. zigzag: forward, left, forward, right. A pause
 * (wheels at zero) separates every move. */
#define TOUR_SHAPE_TOUR   0U
#define TOUR_SHAPE_SQUARE 1U
#define TOUR_SHAPE_ZIGZAG 2U
static uint8_t tour_shape;
/* Open loop (default): fixed duty, independent of the encoders, a pause is a real
 * stop. P: closed-loop RPM, needs encoders that read positive when driving forward. */
static uint8_t tour_open;
static uint32_t tour_duty_pct;       /* open loop: straight duty */
static uint32_t tour_turn_duty_pct;  /* open loop: outer wheel duty in a turn */
static float tour_open_left;         /* open loop: current side command, -1..1 */
static float tour_open_right;
static uint32_t tour_pass;
static uint32_t tour_deadline_ms;
static uint32_t tour_speed_rpm;
static uint32_t tour_turn_rpm;
static uint32_t tour_forward_ms;
static uint32_t tour_turn_ms;
static uint32_t tour_back_ms;
static uint32_t tour_pause_ms;
/* Inner wheel during a turn, percent of the turn speed: -100 spins in place,
 * 0 pivots on the inner side, >0 is an arc. The 4-wheel car cannot spin on the
 * floor (27/12), so the default is an arc like the open-loop demo's curve. */
static int32_t tour_inner_pct;
static uint8_t motion_initialized;

int motor_console_square_active(void)
{
    return auto_route_step >= AUTO_ROUTE_SQUARE_FORWARD;
}

static float wheel_duty(motor_id_t wheel)
{
    if ((pi_duty_mask & (1U << (unsigned int)wheel)) != 0U) return pi_duty[wheel];
    switch (wheel)
    {
        case MOTOR_FRONT_LEFT: return duty_front_left;
        case MOTOR_FRONT_RIGHT: return duty_front_right;
        case MOTOR_REAR_LEFT: return duty_rear_left;
        case MOTOR_REAR_RIGHT: return duty_rear_right;
        default: return 0.0F;
    }
}

static unsigned long duty_percent(float duty)
{
    return (unsigned long)((duty * 100.0F) + 0.5F);
}

static long scaled_long(float value, float scale)
{
    float scaled = value * scale;
    return (long)(scaled + ((scaled >= 0.0F) ? 0.5F : -0.5F));
}

static void print_duties(void)
{
    (void)STATUS_INFO(
        "duties: FL=%lu%%, FR=%lu%%, RL=%lu%%, RR=%lu%%",
        duty_percent(duty_front_left), duty_percent(duty_front_right),
        duty_percent(duty_rear_left), duty_percent(duty_rear_right));
}

static void reset_report_baseline(uint32_t now_ms)
{
    previous_left_total = encoder_get_total_counts(MOTOR_REAR_LEFT);
    previous_right_total = encoder_get_total_counts(MOTOR_REAR_RIGHT);
    next_report_ms = now_ms;
}

static void print_help(void)
{
    (void)STATUS_INFO(
        "commands: start | start left | start right | start front left | start front right");
    (void)STATUS_INFO(
        "groups: start group left | start group right | forward | reverse | stop | duty | help");
    (void)STATUS_INFO(
        "maneuvers: turn left | turn right | rotate left | rotate right");
    (void)STATUS_INFO(
        "auto route: route demo | route box <turn_ms> | route status | route stop");
    (void)STATUS_INFO(
        "route (no cable): route tour|square|zigzag [loop] | route show | route status");
    (void)STATUS_INFO(
        "route set mode open|p | duty|tduty <%%> | speed|turn <rpm> | fwd|turnms|back|pause <ms>");
    (void)STATUS_INFO(
        "route set inner -100..100 (%% of turn speed; -100 spin, 20 arc default)");
    (void)STATUS_INFO(
        "set duty: duty fl 0..100 | duty fr 0..100 | duty rl 0..100 | duty rr 0..100");
    (void)STATUS_INFO(
        "safety/test: stop (immediate sleep) | ramp stop | coast | brake | limit 0..100 | limit");
    (void)STATUS_INFO(
        "PI timing: pi period | pi period 10..100 (milliseconds)");
    (void)STATUS_INFO(
        "P speed: p | p target <left_rpm> <right_rpm> | p gain <left> <right> | p on | p off");
    (void)STATUS_INFO(
        "gyro: imu (one line) | imu on (5 Hz stream) | imu off");
    (void)STATUS_INFO(
        "log: enc off (mute encoder rear line on USART1) | enc on");
}

static robot_result_t apply_motor_command(void);

const char *robot_result_name(robot_result_t result)
{
    switch (result)
    {
        case ROBOT_OK: return "ok";
        case ROBOT_ERROR_NOT_INITIALIZED: return "not initialized";
        case ROBOT_ERROR_DRIVER_NOT_ENABLED: return "driver not enabled";
        case ROBOT_ERROR_MOTOR_COMMAND: return "motor command rejected";
        case ROBOT_ERROR_INVALID_STATE: return "invalid robot state";
        case ROBOT_ERROR_INVALID_ARGUMENT: return "invalid argument";
        default: return "unknown robot error";
    }
}

static robot_result_t robot_result_from_motor(motor_control_result_t result)
{
    if (result == MOTOR_CONTROL_OK) return ROBOT_OK;
    if (result == MOTOR_CONTROL_ERROR_NOT_INITIALIZED)
        return ROBOT_ERROR_NOT_INITIALIZED;
    if (result == MOTOR_CONTROL_ERROR_NOT_ENABLED)
        return ROBOT_ERROR_DRIVER_NOT_ENABLED;
    return ROBOT_ERROR_MOTOR_COMMAND;
}

static robot_result_t start_mode(motor_console_mode_t mode, uint32_t now_ms)
{
    motor_control_result_t motor_result;
    robot_result_t result;

    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    /* Clear a prior command before enabling the requested wheel(s). */
    speed_controller_set_enabled(console_speed_controllers, 0);
    motor_result = motor_control_enable();
    if (motor_result != MOTOR_CONTROL_OK)
        return robot_result_from_motor(motor_result);
    console_mode = mode;
    reset_report_baseline(now_ms);
    result = apply_motor_command();
    if (result != ROBOT_OK)
    {
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)motor_control_stop_all();
        return result;
    }

    if (mode == MOTOR_CONSOLE_REAR_BOTH)
        (void)STATUS_INFO("command accepted: start (RL=%lu%%, RR=%lu%%)",
                             duty_percent(wheel_duty(MOTOR_REAR_LEFT)), duty_percent(wheel_duty(MOTOR_REAR_RIGHT)));
    else if (mode == MOTOR_CONSOLE_REAR_LEFT)
        (void)STATUS_INFO("command accepted: start left, duty=%lu%%",
                             duty_percent(wheel_duty(MOTOR_REAR_LEFT)));
    else if (mode == MOTOR_CONSOLE_REAR_RIGHT)
        (void)STATUS_INFO("command accepted: start right, duty=%lu%%",
                             duty_percent(wheel_duty(MOTOR_REAR_RIGHT)));
    else if (mode == MOTOR_CONSOLE_FRONT_LEFT)
        (void)STATUS_INFO("command accepted: start front left, duty=%lu%% (no encoder)",
                             duty_percent(wheel_duty(MOTOR_FRONT_LEFT)));
    else if (mode == MOTOR_CONSOLE_FRONT_RIGHT)
        (void)STATUS_INFO("command accepted: start front right, duty=%lu%% (no encoder)",
                             duty_percent(wheel_duty(MOTOR_FRONT_RIGHT)));
    else if (mode == MOTOR_CONSOLE_GROUP_LEFT)
        (void)STATUS_INFO("command accepted: start group left (FL=%lu%%, RL=%lu%%)",
                             duty_percent(wheel_duty(MOTOR_FRONT_LEFT)), duty_percent(wheel_duty(MOTOR_REAR_LEFT)));
    else if (mode == MOTOR_CONSOLE_GROUP_RIGHT)
        (void)STATUS_INFO("command accepted: start group right (FR=%lu%%, RR=%lu%%)",
                             duty_percent(wheel_duty(MOTOR_FRONT_RIGHT)), duty_percent(wheel_duty(MOTOR_REAR_RIGHT)));
    return ROBOT_OK;
}

static const char *auto_route_step_name(auto_route_step_t step)
{
    switch (step)
    {
        case AUTO_ROUTE_FORWARD_1: return "forward 1/4";
        case AUTO_ROUTE_TURN_LEFT: return "turn left";
        case AUTO_ROUTE_FORWARD_2: return "forward 2/4";
        case AUTO_ROUTE_TURN_RIGHT: return "turn right";
        case AUTO_ROUTE_FORWARD_3: return "forward 3/4";
        case AUTO_ROUTE_ROTATE_180: return "rotate left 180 (timed)";
        case AUTO_ROUTE_FINAL_FORWARD: return "final forward 4/4";
        case AUTO_ROUTE_SQUARE_FORWARD: return "box forward";
        case AUTO_ROUTE_SQUARE_PAUSE_TURN: return "box stop before right turn";
        case AUTO_ROUTE_SQUARE_ROTATE_RIGHT: return "box rotate right";
        case AUTO_ROUTE_SQUARE_PAUSE_FORWARD: return "box stop before forward";
        default: return "idle";
    }
}

static void select_auto_route_step(auto_route_step_t step, uint32_t now_ms)
{
    uint32_t duration_ms = 0U;

    auto_route_step = step;
    switch (step)
    {
        case AUTO_ROUTE_FORWARD_1:
        case AUTO_ROUTE_FORWARD_2:
        case AUTO_ROUTE_FORWARD_3:
            console_mode = MOTOR_CONSOLE_ALL_FORWARD;
            duration_ms = AUTO_ROUTE_FORWARD_MS;
            break;
        case AUTO_ROUTE_TURN_LEFT:
            console_mode = MOTOR_CONSOLE_TURN_LEFT;
            duration_ms = AUTO_ROUTE_TURN_LEFT_MS;
            break;
        case AUTO_ROUTE_TURN_RIGHT:
            console_mode = MOTOR_CONSOLE_TURN_RIGHT;
            duration_ms = AUTO_ROUTE_TURN_RIGHT_MS;
            break;
        case AUTO_ROUTE_ROTATE_180:
            console_mode = MOTOR_CONSOLE_ROTATE_LEFT;
            duration_ms = AUTO_ROUTE_ROTATE_180_MS;
            break;
        case AUTO_ROUTE_FINAL_FORWARD:
            console_mode = MOTOR_CONSOLE_ALL_FORWARD;
            duration_ms = AUTO_ROUTE_FINAL_FORWARD_MS;
            break;
        default:
            return;
    }

    auto_route_deadline_ms = now_ms + duration_ms;
    (void)STATUS_INFO("route step: %s, duration=%lu ms",
                         auto_route_step_name(step), (unsigned long)duration_ms);
}

static void start_auto_route(uint32_t now_ms)
{
    motor_control_result_t result;
    pi_duty_mask = 0U;
    speed_controller_set_enabled(console_speed_controllers, 0);
    result = motor_control_enable();
    if (result != MOTOR_CONTROL_OK)
    {
        auto_route_step = AUTO_ROUTE_IDLE;
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)STATUS_WARN("route rejected: %s",
                                motor_control_result_name(result));
        return;
    }
    last_route_stop_reason = "none";
    last_route_override_command = NULL;
    reset_report_baseline(now_ms);
    (void)STATUS_INFO(
        "route demo started; final forward lasts 4 s, then all wheels stop");
    select_auto_route_step(AUTO_ROUTE_FORWARD_1, now_ms);
}

static void stop_auto_route(const char *message)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    last_route_stop_reason = message;
    pi_duty_mask = 0U;
    last_route_override_command = NULL;
    tour_active = 0U;
    speed_controller_set_enabled(console_speed_controllers, 0);
    (void)motor_control_stop_all();
    console_mode = MOTOR_CONSOLE_STOPPED;
    (void)STATUS_INFO("%s", message);
}

static void start_square_route(uint32_t now_ms, uint32_t turn_ms)
{
    motor_control_result_t result;
    if (motion_initialized == 0U)
    {
        (void)STATUS_WARN("route box rejected: motor not initialized");
        return;
    }
    speed_controller_set_enabled(console_speed_controllers, 0);
    (void)motor_control_stop_all();
    result = motor_control_enable();
    if (result != MOTOR_CONTROL_OK)
    {
        stop_auto_route("route box rejected; motors stopped");
        return;
    }
    pi_duty_mask = 0U;
    tour_active = 0U;
    square_route_side = 0U;
    square_route_turn_ms = turn_ms;
    last_route_stop_reason = "none";
    last_route_override_command = NULL;
    auto_route_step = AUTO_ROUTE_SQUARE_FORWARD;
    auto_route_deadline_ms = now_ms + SQUARE_ROUTE_FORWARD_MS;
    console_mode = MOTOR_CONSOLE_ALL_FORWARD;
    reset_report_baseline(now_ms);
    (void)STATUS_INFO("route box started: forward=10000 ms, turn=%lu ms, pause=500 ms",
                      (unsigned long)turn_ms);
}

static void update_square_route(uint32_t now_ms)
{
    motor_control_result_t result;
    switch (auto_route_step)
    {
        case AUTO_ROUTE_SQUARE_FORWARD:
            result = motor_control_brake_all();
            if (result != MOTOR_CONTROL_OK) break;
            console_mode = MOTOR_CONSOLE_STOPPED;
            auto_route_step = AUTO_ROUTE_SQUARE_PAUSE_TURN;
            auto_route_deadline_ms = now_ms + SQUARE_ROUTE_PAUSE_MS;
            (void)STATUS_INFO("route box: side %u/4 complete; stopped",
                              (unsigned int)(square_route_side + 1U));
            return;
        case AUTO_ROUTE_SQUARE_PAUSE_TURN:
            result = motor_control_enable();
            if (result != MOTOR_CONTROL_OK) break;
            console_mode = MOTOR_CONSOLE_ROTATE_RIGHT;
            auto_route_step = AUTO_ROUTE_SQUARE_ROTATE_RIGHT;
            auto_route_deadline_ms = now_ms + square_route_turn_ms;
            (void)STATUS_INFO("route box: rotate right, duration=%lu ms",
                              (unsigned long)square_route_turn_ms);
            return;
        case AUTO_ROUTE_SQUARE_ROTATE_RIGHT:
            result = motor_control_brake_all();
            if (result != MOTOR_CONTROL_OK) break;
            console_mode = MOTOR_CONSOLE_STOPPED;
            auto_route_step = AUTO_ROUTE_SQUARE_PAUSE_FORWARD;
            auto_route_deadline_ms = now_ms + SQUARE_ROUTE_PAUSE_MS;
            square_route_side = (uint8_t)((square_route_side + 1U) % 4U);
            (void)STATUS_INFO("route box: turn complete; stopped");
            return;
        case AUTO_ROUTE_SQUARE_PAUSE_FORWARD:
            result = motor_control_enable();
            if (result != MOTOR_CONTROL_OK) break;
            console_mode = MOTOR_CONSOLE_ALL_FORWARD;
            auto_route_step = AUTO_ROUTE_SQUARE_FORWARD;
            auto_route_deadline_ms = now_ms + SQUARE_ROUTE_FORWARD_MS;
            (void)STATUS_INFO("route box: forward side %u/4, duration=10000 ms",
                              (unsigned int)(square_route_side + 1U));
            return;
        default:
            break;
    }
    stop_auto_route("route box error; motors stopped");
}

static void update_auto_route(uint32_t now_ms)
{
    auto_route_step_t next_step;

    if ((auto_route_step == AUTO_ROUTE_IDLE) ||
        ((int32_t)(now_ms - auto_route_deadline_ms) < 0)) return;

    if (auto_route_step >= AUTO_ROUTE_SQUARE_FORWARD)
    {
        update_square_route(now_ms);
        return;
    }

    switch (auto_route_step)
    {
        case AUTO_ROUTE_FORWARD_1: next_step = AUTO_ROUTE_TURN_LEFT; break;
        case AUTO_ROUTE_TURN_LEFT: next_step = AUTO_ROUTE_FORWARD_2; break;
        case AUTO_ROUTE_FORWARD_2: next_step = AUTO_ROUTE_TURN_RIGHT; break;
        case AUTO_ROUTE_TURN_RIGHT: next_step = AUTO_ROUTE_FORWARD_3; break;
        case AUTO_ROUTE_FORWARD_3: next_step = AUTO_ROUTE_ROTATE_180; break;
        case AUTO_ROUTE_ROTATE_180: next_step = AUTO_ROUTE_FINAL_FORWARD; break;
        case AUTO_ROUTE_FINAL_FORWARD:
            stop_auto_route("route demo complete; all wheels stopped");
            return;
        default:
            stop_auto_route("route state invalid; all wheels stopped");
            return;
    }
    select_auto_route_step(next_step, now_ms);
}

static void tour_defaults(void)
{
    tour_speed_rpm = 150U;   /* 30 %, about 0.51 m/s with 65 mm wheels */
    tour_turn_rpm = 200U;    /* 40 %; Kp 0.02 needs this much to spin on the floor */
    tour_forward_ms = 5000U;
    tour_turn_ms = 800U;
    tour_back_ms = 1600U;
    tour_pause_ms = 400U;
    tour_inner_pct = 20;
    tour_open = 1U;
    tour_duty_pct = 100U;
    tour_turn_duty_pct = 100U;
}

static void tour_add(float left_rpm, float right_rpm, uint32_t duration_ms, const char *name)
{
    if ((duration_ms == 0U) || (tour_length >= TOUR_MAX_STEPS)) return;
    tour_steps[tour_length].left_rpm = left_rpm;
    tour_steps[tour_length].right_rpm = right_rpm;
    tour_steps[tour_length].duration_ms = duration_ms;
    tour_steps[tour_length].name = name;
    ++tour_length;
}

static void tour_build(void)
{
    /* Open loop: side commands as duty fractions; P: RPM targets. */
    float v = (tour_open != 0U) ? (float)tour_duty_pct / 100.0F : (float)tour_speed_rpm;
    float w = (tour_open != 0U) ? (float)tour_turn_duty_pct / 100.0F : (float)tour_turn_rpm;
    float inner = w * (float)tour_inner_pct / 100.0F;
    tour_length = 0U;
    if (tour_shape != TOUR_SHAPE_TOUR)
    {
        tour_add(v, v, tour_forward_ms, "forward");
        tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
        tour_add(inner, w, tour_turn_ms, "left 90");
        tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
        if (tour_shape == TOUR_SHAPE_ZIGZAG)
        {
            tour_add(v, v, tour_forward_ms, "forward");
            tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
            tour_add(w, inner, tour_turn_ms, "right 90");
            tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
        }
        return;
    }
    tour_add(v, v, tour_forward_ms, "forward 1/3");
    tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
    tour_add(inner, w, tour_turn_ms, "left 90");
    tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
    tour_add(v, v, tour_forward_ms, "forward 2/3");
    tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
    tour_add(w, inner, tour_turn_ms, "right 90");
    tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
    tour_add(v, v, tour_forward_ms, "forward 3/3");
    tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
    tour_add(inner, w, tour_back_ms, "rotate 180");
    if (tour_loop != 0U) tour_add(0.0F, 0.0F, tour_pause_ms, "pause");
}

static int tour_select(uint32_t now_ms)
{
    const tour_step_t *next = &tour_steps[tour_index];
    float scale = (tour_open != 0U) ? 100.0F : 1.0F;
    if (tour_open != 0U)
    {
        tour_open_left = next->left_rpm;
        tour_open_right = next->right_rpm;
    }
    else if (robot_set_rear_speed_targets(next->left_rpm, next->right_rpm) != ROBOT_OK)
        return -1;
    tour_deadline_ms = now_ms + next->duration_ms;
    (void)STATUS_INFO("tour step %lu/%lu (pass %lu): %s L=%ld R=%ld %s, %lu ms",
                      (unsigned long)(tour_index + 1U), (unsigned long)tour_length,
                      (unsigned long)tour_pass, next->name,
                      scaled_long(next->left_rpm, scale), scaled_long(next->right_rpm, scale),
                      (tour_open != 0U) ? "% duty" : "rpm",
                      (unsigned long)next->duration_ms);
    return 0;
}

static const char *tour_shape_name(uint8_t shape)
{
    if (shape == TOUR_SHAPE_SQUARE) return "square";
    if (shape == TOUR_SHAPE_ZIGZAG) return "zigzag";
    return "tour";
}

static void start_tour(uint32_t now_ms, uint8_t loop, uint8_t shape)
{
    robot_result_t result = ROBOT_ERROR_INVALID_ARGUMENT;
    auto_route_step = AUTO_ROUTE_IDLE;
    pi_duty_mask = 0U;
    last_route_stop_reason = "none";
    last_route_override_command = NULL;
    tour_active = 0U;
    tour_loop = loop;
    tour_shape = shape;
    tour_build();
    tour_index = 0U;
    tour_pass = 1U;
    if (tour_open != 0U)
    {
        speed_controller_set_enabled(console_speed_controllers, 0);
        tour_open_left = 0.0F;
        tour_open_right = 0.0F;
        result = robot_result_from_motor(motor_control_enable());
        if (result == ROBOT_OK)
        {
            console_mode = MOTOR_CONSOLE_TOUR_OPEN;
            reset_report_baseline(now_ms);
        }
    }
    /* P: the first step always moves (speed and forward time are never zero). */
    else if (robot_set_rear_speed_targets(tour_steps[0].left_rpm,
                                          tour_steps[0].right_rpm) == ROBOT_OK)
        result = robot_enable_rear_speed_control();
    if (result != ROBOT_OK)
    {
        speed_controller_set_enabled(console_speed_controllers, 0);
        (void)motor_control_stop_all();
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)STATUS_WARN("route tour rejected: %s", robot_result_name(result));
        return;
    }
    tour_active = 1U;
    (void)STATUS_INFO("route tour started (%s, %s); the cable can be removed; stop with "
                      "'route stop', 'stop' or the power switch",
                      tour_shape_name(shape),
                      (loop != 0U) ? "loop until stopped" : "one pass");
    (void)STATUS_INFO("route control: %s",
                      (tour_open != 0U) ? "open loop (fixed duty, no encoder)"
                                        : "P speed control (encoders)");
    (void)tour_select(now_ms);
}

static void update_tour(uint32_t now_ms)
{
    if (tour_active == 0U) return;
    if ((tour_open != 0U) ? (console_mode != MOTOR_CONSOLE_TOUR_OPEN)
                          : ((console_mode != MOTOR_CONSOLE_P_CONTROL) ||
                             (speed_controller_is_enabled(console_speed_controllers) == 0)))
    {
        /* STOP from the Pi, a failsafe or a motor fault took the wheels away. */
        tour_active = 0U;
        last_route_stop_reason = "route tour ended: speed control was stopped";
        (void)STATUS_INFO("%s", last_route_stop_reason);
        return;
    }
    if ((int32_t)(now_ms - tour_deadline_ms) < 0) return;
    if (++tour_index >= tour_length)
    {
        if (tour_loop == 0U)
        {
            tour_active = 0U;
            if (tour_open != 0U)
            {
                (void)motor_control_stop_all();
                console_mode = MOTOR_CONSOLE_STOPPED;
            }
            else
                (void)robot_disable_rear_speed_control();
            last_route_stop_reason = "route tour complete; all wheels stopped";
            (void)STATUS_INFO("%s", last_route_stop_reason);
            return;
        }
        tour_index = 0U;
        ++tour_pass;
    }
    if (tour_select(now_ms) != 0) stop_auto_route("route tour target rejected; all wheels stopped");
}

static void print_tour_settings(void)
{
    (void)STATUS_INFO("route tour: mode=%s, duty=%lu %%, tduty=%lu %%, speed=%lu rpm, "
                      "turn=%lu rpm, inner=%ld %%, fwd=%lu ms, turnms=%lu ms, back=%lu ms, "
                      "pause=%lu ms",
                      (tour_open != 0U) ? "open" : "p",
                      (unsigned long)tour_duty_pct, (unsigned long)tour_turn_duty_pct,
                      (unsigned long)tour_speed_rpm, (unsigned long)tour_turn_rpm,
                      (long)tour_inner_pct, (unsigned long)tour_forward_ms,
                      (unsigned long)tour_turn_ms, (unsigned long)tour_back_ms,
                      (unsigned long)tour_pause_ms);
}

static void execute_tour_setting(const char *text)
{
    static const struct
    {
        const char *prefix;
        uint32_t *value;
        uint32_t min;
        uint32_t max;
    } settings[] = {
        { "duty ", &tour_duty_pct, 1U, 100U },
        { "tduty ", &tour_turn_duty_pct, 1U, 100U },
        { "speed ", &tour_speed_rpm, 1U, 500U },
        { "turn ", &tour_turn_rpm, 1U, 500U },
        { "fwd ", &tour_forward_ms, 100U, 10000U },
        { "turnms ", &tour_turn_ms, 50U, 10000U },
        { "back ", &tour_back_ms, 50U, 10000U },
        { "pause ", &tour_pause_ms, 0U, 5000U },
    };
    if ((strcmp(text, "mode open") == 0) || (strcmp(text, "mode p") == 0))
    {
        tour_open = (uint8_t)(text[5] == 'o');
        print_tour_settings();
        if (tour_active != 0U)
            (void)STATUS_INFO("route tour: new values apply at the next route start");
        return;
    }
    if (strncmp(text, "inner ", 6U) == 0)
    {
        const char *number = text + 6U;
        char *end;
        long value;
        if ((*number == '-') || ((*number >= '0') && (*number <= '9')))
        {
            value = strtol(number, &end, 10);
            if ((end != number) && (*end == '\0') && (value >= -100L) && (value <= 100L))
            {
                tour_inner_pct = (int32_t)value;
                print_tour_settings();
                return;
            }
        }
        (void)STATUS_WARN("invalid route inner; use -100 (spin) .. 0 (pivot) .. 100");
        return;
    }
    for (size_t i = 0U; i < sizeof(settings) / sizeof(settings[0]); ++i)
    {
        size_t length = strlen(settings[i].prefix);
        const char *number = text + length;
        char *end;
        unsigned long value;
        if (strncmp(text, settings[i].prefix, length) != 0) continue;
        if ((*number < '0') || (*number > '9')) break;
        value = strtoul(number, &end, 10);
        if ((*end != '\0') || (value < settings[i].min) || (value > settings[i].max)) break;
        *settings[i].value = (uint32_t)value;
        print_tour_settings();
        if (tour_active != 0U)
            (void)STATUS_INFO("route tour: new values apply at the next route start");
        return;
    }
    (void)STATUS_WARN("invalid route setting; mode open|p, duty|tduty 1..100 %%, "
                      "speed|turn 1..500 rpm, fwd 100..10000 ms, turnms|back 50..10000 ms, "
                      "pause 0..5000 ms");
}

static robot_result_t select_manual_maneuver(motor_console_mode_t mode, const char *name)
{
    uint32_t now_ms = HAL_GetTick();
    motor_control_result_t motor_result;
    robot_result_t result;

    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 0);
    motor_result = motor_control_enable();
    if (motor_result != MOTOR_CONTROL_OK)
        return robot_result_from_motor(motor_result);
    console_mode = mode;
    reset_report_baseline(now_ms);
    result = apply_motor_command();
    if (result != ROBOT_OK)
    {
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)motor_control_stop_all();
        return result;
    }
    (void)STATUS_INFO("command accepted: %s", name);
    return ROBOT_OK;
}

robot_result_t robot_start_rear_pair(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_REAR_BOTH, HAL_GetTick());
}

robot_result_t robot_start_rear_left(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_REAR_LEFT, HAL_GetTick());
}

robot_result_t robot_start_rear_right(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_REAR_RIGHT, HAL_GetTick());
}

robot_result_t robot_start_front_left(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_FRONT_LEFT, HAL_GetTick());
}

robot_result_t robot_start_front_right(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_FRONT_RIGHT, HAL_GetTick());
}

robot_result_t robot_start_left_group(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_GROUP_LEFT, HAL_GetTick());
}

robot_result_t robot_start_right_group(void)
{
    auto_route_step = AUTO_ROUTE_IDLE;
    return start_mode(MOTOR_CONSOLE_GROUP_RIGHT, HAL_GetTick());
}

robot_result_t robot_forward(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_ALL_FORWARD, "forward");
}

robot_result_t robot_reverse(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_ALL_REVERSE, "reverse");
}

robot_result_t robot_turn_left(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_TURN_LEFT, "turn left");
}

robot_result_t robot_turn_right(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_TURN_RIGHT, "turn right");
}

robot_result_t robot_rotate_left(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_ROTATE_LEFT, "rotate left");
}

robot_result_t robot_rotate_right(void)
{
    return select_manual_maneuver(MOTOR_CONSOLE_ROTATE_RIGHT, "rotate right");
}

robot_result_t robot_set_wheel_duty_percent(uint8_t wheel, uint8_t percent)
{
    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    if ((wheel >= (uint8_t)MOTOR_COUNT) || (percent > 100U))
        return ROBOT_ERROR_INVALID_ARGUMENT;
    pi_duty[wheel] = (float)percent * 0.01F;
    pi_duty_mask |= (uint8_t)(1U << wheel);
    return ROBOT_OK;
}

robot_result_t robot_stop(void)
{
    motor_control_result_t result;
    pi_duty_mask = 0U;
    if (auto_route_step != AUTO_ROUTE_IDLE)
    {
        last_route_stop_reason = "route stopped by motor stop request";
        last_route_override_command = NULL;
    }
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 0);
    result = motor_control_stop_all();
    console_mode = MOTOR_CONSOLE_STOPPED;
    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    if (result != MOTOR_CONTROL_OK) return robot_result_from_motor(result);
    (void)STATUS_INFO("command accepted: stop; all wheels disabled");
    return ROBOT_OK;
}

robot_result_t robot_set_rear_speed_targets(float left_rpm, float right_rpm)
{
    if ((motion_initialized == 0U) || (console_speed_controllers == 0))
        return ROBOT_ERROR_NOT_INITIALIZED;
    if (!isfinite(left_rpm) || !isfinite(right_rpm) ||
        (fabsf(left_rpm) > SPEED_CONTROLLER_MAX_TARGET_RPM) ||
        (fabsf(right_rpm) > SPEED_CONTROLLER_MAX_TARGET_RPM))
        return ROBOT_ERROR_INVALID_ARGUMENT;
    if ((speed_controller_set_target(console_speed_controllers, SPEED_SIDE_LEFT, left_rpm) != 0) ||
        (speed_controller_set_target(console_speed_controllers, SPEED_SIDE_RIGHT, right_rpm) != 0))
        return ROBOT_ERROR_INVALID_ARGUMENT;
    return ROBOT_OK;
}

robot_result_t robot_set_rear_speed_kp(float kp)
{
    if ((motion_initialized == 0U) || (console_speed_controllers == 0))
        return ROBOT_ERROR_NOT_INITIALIZED;
    if (!isfinite(kp) || (kp <= 0.0F) || (kp > SPEED_CONTROLLER_MAX_KP))
        return ROBOT_ERROR_INVALID_ARGUMENT;
    if ((speed_controller_set_kp(console_speed_controllers, SPEED_SIDE_LEFT, kp) != 0) ||
        (speed_controller_set_kp(console_speed_controllers, SPEED_SIDE_RIGHT, kp) != 0))
        return ROBOT_ERROR_INVALID_ARGUMENT;
    /* Same text as the console "p gain" reply, so com_gui shows the new Kp. */
    (void)STATUS_INFO("p gain updated: L_x10000=%ld,R_x10000=%ld",
                      scaled_long(kp, 10000.0F), scaled_long(kp, 10000.0F));
    return ROBOT_OK;
}

robot_result_t robot_enable_rear_speed_control(void)
{
    motor_control_result_t result;
    const speed_controller_t *left;
    const speed_controller_t *right;
    if ((motion_initialized == 0U) || (console_speed_controllers == 0))
        return ROBOT_ERROR_NOT_INITIALIZED;
    left = speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT);
    right = speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT);
    if (((left->target_rpm == 0.0F) && (right->target_rpm == 0.0F)) ||
        ((left->kp == 0.0F) && (right->kp == 0.0F)))
        return ROBOT_ERROR_INVALID_STATE;
    result = motor_control_enable();
    if (result != MOTOR_CONTROL_OK) return robot_result_from_motor(result);
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 1);
    console_mode = MOTOR_CONSOLE_P_CONTROL;
    reset_report_baseline(HAL_GetTick());
    return ROBOT_OK;
}

robot_result_t robot_disable_rear_speed_control(void)
{
    motor_control_result_t result;
    speed_controller_set_enabled(console_speed_controllers, 0);
    auto_route_step = AUTO_ROUTE_IDLE;
    result = motor_control_stop_all();
    console_mode = MOTOR_CONSOLE_STOPPED;
    if ((motion_initialized == 0U) || (console_speed_controllers == 0))
        return ROBOT_ERROR_NOT_INITIALIZED;
    return robot_result_from_motor(result);
}

robot_result_t robot_get_rear_speed_status(robot_rear_speed_status_t *status)
{
    const speed_controller_t *left;
    const speed_controller_t *right;
    if (status == 0) return ROBOT_ERROR_INVALID_ARGUMENT;
    if ((motion_initialized == 0U) || (console_speed_controllers == 0))
        return ROBOT_ERROR_NOT_INITIALIZED;
    left = speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT);
    right = speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT);
    status->left_target_rpm = left->target_rpm;
    status->right_target_rpm = right->target_rpm;
    status->left_rpm = encoder_get_rpm(MOTOR_REAR_LEFT);
    status->right_rpm = encoder_get_rpm(MOTOR_REAR_RIGHT);
    status->left_filtered_rpm = encoder_get_filtered_rpm(MOTOR_REAR_LEFT);
    status->right_filtered_rpm = encoder_get_filtered_rpm(MOTOR_REAR_RIGHT);
    status->left_kp = left->kp;
    status->right_kp = right->kp;
    status->left_pwm = left->pwm_output;
    status->right_pwm = right->pwm_output;
    status->enabled = (uint8_t)speed_controller_is_enabled(console_speed_controllers);
    status->pwm_limit_percent = (uint8_t)duty_percent(motor_control_get_test_pwm_limit());
    return ROBOT_OK;
}

robot_result_t robot_ramp_stop(void)
{
    motor_control_result_t result;
    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 0);
    if (!motor_control_is_enabled())
    {
        console_mode = MOTOR_CONSOLE_STOPPED;
        return ROBOT_OK;
    }
    console_mode = MOTOR_CONSOLE_RAMP_STOP;
    result = motor_control_set_left_group(0.0F, 0.0F);
    if (result == MOTOR_CONTROL_OK)
        result = motor_control_set_right_group(0.0F, 0.0F);
    if (result != MOTOR_CONTROL_OK) return robot_result_from_motor(result);
    (void)STATUS_INFO("command accepted: ramp stop");
    return ROBOT_OK;
}

robot_result_t robot_coast(void)
{
    motor_control_result_t result;
    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 0);
    result = motor_control_coast_all();
    if (result != MOTOR_CONTROL_OK) return robot_result_from_motor(result);
    console_mode = MOTOR_CONSOLE_COAST;
    (void)STATUS_INFO("command accepted: coast");
    return ROBOT_OK;
}

robot_result_t robot_brake(void)
{
    motor_control_result_t result;
    if (motion_initialized == 0U) return ROBOT_ERROR_NOT_INITIALIZED;
    auto_route_step = AUTO_ROUTE_IDLE;
    speed_controller_set_enabled(console_speed_controllers, 0);
    result = motor_control_brake_all();
    if (result != MOTOR_CONTROL_OK) return robot_result_from_motor(result);
    console_mode = MOTOR_CONSOLE_BRAKE;
    (void)STATUS_INFO("command accepted: brake");
    return ROBOT_OK;
}

/* ===== GUI/USART1 text commands =====
 * This parser handles human-readable commands only. Pi/USART3 uses the
 * binary-frame parser in uart_protocol.c and dispatch in motor_cmd.c.
 */
static void report_robot_error(const char *action, robot_result_t result)
{
    if (result != ROBOT_OK)
        (void)STATUS_WARN("%s rejected: %s", action,
                                robot_result_name(result));
}

static int execute_duty_command(const char *command)
{
    const char *value_text;
    char *end;
    unsigned long percent;
    float *target;
    const char *wheel;

    if (strcmp(command, "duty") == 0)
    {
        print_duties();
        return 1;
    }
    if (strncmp(command, "duty ", 5U) != 0) return 0;

    wheel = command + 5U;
    if (strncmp(wheel, "fl ", 3U) == 0)
    {
        target = &duty_front_left;
        value_text = wheel + 3U;
    }
    else if (strncmp(wheel, "fr ", 3U) == 0)
    {
        target = &duty_front_right;
        value_text = wheel + 3U;
    }
    else if (strncmp(wheel, "rl ", 3U) == 0)
    {
        target = &duty_rear_left;
        value_text = wheel + 3U;
    }
    else if (strncmp(wheel, "rr ", 3U) == 0)
    {
        target = &duty_rear_right;
        value_text = wheel + 3U;
    }
    else
    {
        (void)STATUS_WARN("invalid duty wheel; use fl, fr, rl, or rr");
        return 1;
    }

    percent = strtoul(value_text, &end, 10);
    if ((end == value_text) || (*end != '\0') || (percent > 100UL))
    {
        (void)STATUS_WARN("invalid duty value; use an integer from 0 to 100");
        return 1;
    }

    *target = (float)percent * 0.01F;
    (void)STATUS_INFO("duty updated: %c%c=%lu%%",
                         wheel[0], wheel[1], percent);
    return 1;
}

static int execute_limit_command(const char *command)
{
    char *end;
    unsigned long percent;
    if (strcmp(command, "limit") == 0)
    {
        (void)STATUS_INFO("limit: %lu%%",
                             duty_percent(motor_control_get_test_pwm_limit()));
        return 1;
    }
    if (strncmp(command, "limit ", 6U) != 0) return 0;
    percent = strtoul(command + 6U, &end, 10);
    if ((end == command + 6U) || (*end != '\0') || (percent > 100UL) ||
        (motor_control_set_test_pwm_limit((float)percent * 0.01F) != 0))
    {
        (void)STATUS_WARN("invalid PWM limit; use 0..100");
        return 1;
    }
    (void)STATUS_INFO("limit updated: %lu%%", percent);
    return 1;
}

static int execute_pi_period_command(const char *command)
{
    char *end;
    unsigned long period_ms;
    if (strcmp(command, "pi period") == 0)
    {
        if (console_speed_controllers == 0)
            (void)STATUS_WARN("PI controller is not initialized");
        else
            (void)STATUS_INFO("pi period: %lu ms",
                                 (unsigned long)speed_controller_get_period_ms(
                                     console_speed_controllers));
        return 1;
    }
    if (strncmp(command, "pi period ", 10U) != 0) return 0;
    period_ms = strtoul(command + 10U, &end, 10);
    if ((console_speed_controllers == 0) || (end == command + 10U) ||
        (*end != '\0') || (period_ms > SPEED_CONTROLLER_MAX_PERIOD_MS) ||
        (speed_controller_set_period_ms(console_speed_controllers,
                                        (uint32_t)period_ms) != 0))
    {
        (void)STATUS_WARN("invalid PI period; use an integer from 10 to 100 ms");
        return 1;
    }
    (void)STATUS_INFO("pi period updated: %lu ms", period_ms);
    return 1;
}

static int parse_float_pair(const char *text, float *left, float *right)
{
    char *end;
    float first;
    float second;
    if (text == 0 || left == 0 || right == 0) return -1;
    first = strtof(text, &end);
    if (end == text || !isfinite(first)) return -1;
    while (*end == ' ') ++end;
    second = strtof(end, &end);
    if (!isfinite(second)) return -1;
    while (*end == ' ') ++end;
    if (*end != '\0') return -1;
    *left = first;
    *right = second;
    return 0;
}

static void print_p_status(void)
{
    const speed_controller_t *left;
    const speed_controller_t *right;
    if (console_speed_controllers == 0)
    {
        (void)STATUS_WARN("P controller is not initialized");
        return;
    }
    left = speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT);
    right = speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT);
    (void)STATUS_INFO(
        "p status: enabled=%u; L target_x10=%ld,kp_x10000=%ld,rpm_x10=%ld,pwm_pct=%ld; "
        "R target_x10=%ld,kp_x10000=%ld,rpm_x10=%ld,pwm_pct=%ld",
        (unsigned int)speed_controller_is_enabled(console_speed_controllers),
        scaled_long(left->target_rpm, 10.0F), scaled_long(left->kp, 10000.0F),
        scaled_long(left->measured_rpm, 10.0F), scaled_long(left->pwm_output, 100.0F),
        scaled_long(right->target_rpm, 10.0F), scaled_long(right->kp, 10000.0F),
        scaled_long(right->measured_rpm, 10.0F), scaled_long(right->pwm_output, 100.0F));
}

static int execute_p_command(const char *command)
{
    float left;
    float right;
    robot_result_t result;
    if ((strcmp(command, "p") == 0) || (strcmp(command, "p status") == 0))
    {
        print_p_status();
        return 1;
    }
    if (strcmp(command, "p on") == 0)
    {
        if (console_speed_controllers == 0)
        {
            (void)STATUS_WARN("P controller is not initialized");
            return 1;
        }
        if ((speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT)->target_rpm == 0.0F) &&
            (speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT)->target_rpm == 0.0F))
        {
            (void)STATUS_WARN("set a non-zero P target before p on");
            return 1;
        }
        if ((speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT)->kp == 0.0F) &&
            (speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT)->kp == 0.0F))
        {
            (void)STATUS_WARN("set a non-zero P gain before p on");
            return 1;
        }
        result = robot_enable_rear_speed_control();
        if (result != ROBOT_OK)
        {
            (void)STATUS_WARN("p on rejected: %s",
                                    robot_result_name(result));
            return 1;
        }
        (void)STATUS_INFO("p enabled; PWM starts at zero and is ramp-limited");
        return 1;
    }
    if (strcmp(command, "p off") == 0)
    {
        result = robot_disable_rear_speed_control();
        if (result == ROBOT_OK)
            (void)STATUS_INFO("p disabled; motors stopped");
        else
            (void)STATUS_WARN("p off rejected: %s", robot_result_name(result));
        return 1;
    }
    if (strncmp(command, "p target ", 9U) == 0)
    {
        if ((parse_float_pair(command + 9U, &left, &right) != 0) ||
            (robot_set_rear_speed_targets(left, right) != ROBOT_OK))
        {
            (void)STATUS_WARN("invalid P target; use two RPM values from -500 to 500");
            return 1;
        }
        (void)STATUS_INFO("p target updated: L_x10=%ld,R_x10=%ld",
                             scaled_long(left, 10.0F), scaled_long(right, 10.0F));
        return 1;
    }
    if (strncmp(command, "p gain ", 7U) == 0)
    {
        if ((console_speed_controllers == 0) ||
            (parse_float_pair(command + 7U, &left, &right) != 0) ||
            (left < 0.0F) || (left > SPEED_CONTROLLER_MAX_KP) ||
            (right < 0.0F) || (right > SPEED_CONTROLLER_MAX_KP) ||
            (speed_controller_set_kp(console_speed_controllers, SPEED_SIDE_LEFT, left) != 0) ||
            (speed_controller_set_kp(console_speed_controllers, SPEED_SIDE_RIGHT, right) != 0))
        {
            (void)STATUS_WARN("invalid P gain; use two values from 0.0000 to 0.0500");
            return 1;
        }
        (void)STATUS_INFO("p gain updated: L_x10000=%ld,R_x10000=%ld",
                             scaled_long(left, 10000.0F), scaled_long(right, 10000.0F));
        return 1;
    }
    return 0;
}

/* Return literals because the status task formats queued strings later. */
static const char *route_override_command_name(const char *command)
{
    static const char * const manual_commands[] = {
        "start", "start left", "start right", "start front left",
        "start front right", "start group left", "start group right",
        "forward", "start all", "reverse", "turn left", "turn right",
        "rotate left", "rotate right", "stop", "ramp stop", "coast",
        "brake", "p on", "p off"
    };
    static const char * const settings[] = {
        "duty", "limit", "pi period", "p target", "p gain"
    };
    for (size_t index = 0U;
         index < (sizeof(manual_commands) / sizeof(manual_commands[0])); ++index)
    {
        if (strcmp(command, manual_commands[index]) == 0) return manual_commands[index];
    }
    for (size_t index = 0U; index < (sizeof(settings) / sizeof(settings[0])); ++index)
    {
        const size_t length = strlen(settings[index]);
        if (strncmp(command, settings[index], length) == 0 && command[length] == ' ')
            return settings[index];
    }
    return NULL;
}

static void execute_command(uint32_t now_ms)
{
    char *command = console_line;
    size_t length;

    while (*command == ' ') ++command;
    length = strlen(command);
    while ((length > 0U) && (command[length - 1U] == ' ')) command[--length] = '\0';

    for (size_t index = 0U; index < length; ++index)
    {
        if ((command[index] >= 'A') && (command[index] <= 'Z'))
            command[index] = (char)(command[index] - 'A' + 'a');
    }

    if ((strcmp(command, "enc on") == 0) || (strcmp(command, "enc off") == 0))
    {
        encoder_log_enabled = (uint8_t)(strcmp(command, "enc on") == 0);
        (void)STATUS_INFO("encoder log %s", encoder_log_enabled ? "on" : "off");
        return;
    }
    if (strcmp(command, "imu") == 0)
    {
        mpu6050_print_status();
        return;
    }
    if ((strcmp(command, "imu on") == 0) || (strcmp(command, "imu off") == 0))
    {
        int stream_on = strcmp(command, "imu on") == 0;
        mpu6050_set_stream(stream_on);
        (void)STATUS_INFO("imu stream %s", stream_on ? "on" : "off");
        return;
    }

    const int square_active = motor_console_square_active();
    if ((strcmp(command, "route stop") == 0) ||
        (square_active && strcmp(command, "stop") == 0))
    {
        stop_auto_route("route stopped by command; all wheels disabled");
        return;
    }
    if (square_active)
    {
        if (strcmp(command, "p off") == 0)
        {
            speed_controller_set_enabled(console_speed_controllers, 0);
            (void)STATUS_INFO("p disabled; box route continues");
            return;
        }
        if (strncmp(command, "route box ", 10U) == 0)
        {
            (void)STATUS_INFO("route box already active: turn=%lu ms",
                              (unsigned long)square_route_turn_ms);
            return;
        }
        /* Only status queries and the explicit stops above may pass. */
        if ((strcmp(command, "route status") != 0) && (strcmp(command, "help") != 0) &&
            (strcmp(command, "?") != 0) && (strcmp(command, "p") != 0) &&
            (strcmp(command, "duty") != 0) && (strcmp(command, "limit") != 0) &&
            (strcmp(command, "pi period") != 0))
        {
            if (length > 0U)
                (void)STATUS_WARN("box route active; command ignored; use stop or route stop");
            return;
        }
    }

    if (strcmp(command, "route demo") == 0)
    {
        tour_active = 0U;
        start_auto_route(now_ms);
        return;
    }
    if (strncmp(command, "route box ", 10U) == 0)
    {
        char *end;
        unsigned long turn_ms = strtoul(command + 10U, &end, 10);
        if ((end == command + 10U) || (*end != '\0') ||
            (turn_ms < SQUARE_ROUTE_MIN_TURN_MS) ||
            (turn_ms > SQUARE_ROUTE_MAX_TURN_MS))
        {
            (void)STATUS_WARN("route box rejected: turn_ms must be 100..5000");
            return;
        }
        start_square_route(now_ms, (uint32_t)turn_ms);
        return;
    }
    if ((strcmp(command, "route tour") == 0) || (strcmp(command, "route tour loop") == 0))
    {
        start_tour(now_ms, (uint8_t)(command[10] != '\0'), TOUR_SHAPE_TOUR);
        return;
    }
    if ((strcmp(command, "route square") == 0) || (strcmp(command, "route square loop") == 0))
    {
        start_tour(now_ms, (uint8_t)(command[12] != '\0'), TOUR_SHAPE_SQUARE);
        return;
    }
    if ((strcmp(command, "route zigzag") == 0) || (strcmp(command, "route zigzag loop") == 0))
    {
        start_tour(now_ms, (uint8_t)(command[12] != '\0'), TOUR_SHAPE_ZIGZAG);
        return;
    }
    if (strncmp(command, "route set ", 10U) == 0)
    {
        execute_tour_setting(command + 10U);
        return;
    }
    if (strcmp(command, "route show") == 0)
    {
        print_tour_settings();
        return;
    }
    if (strcmp(command, "route status") == 0)
    {
        if (tour_active != 0U)
            (void)STATUS_INFO("route status: tour step %lu/%lu (pass %lu): %s",
                              (unsigned long)(tour_index + 1U), (unsigned long)tour_length,
                              (unsigned long)tour_pass, tour_steps[tour_index].name);
        else if (square_active)
            (void)STATUS_INFO("route status: %s, side=%u/4, turn=%lu ms",
                              auto_route_step_name(auto_route_step),
                              (unsigned int)(square_route_side + 1U),
                              (unsigned long)square_route_turn_ms);
        else if (auto_route_step == AUTO_ROUTE_IDLE)
        {
            if (last_route_override_command != NULL)
                (void)STATUS_INFO("route status: idle, last=%s, command=\"%s\"",
                                  last_route_stop_reason, last_route_override_command);
            else
                (void)STATUS_INFO("route status: idle, last=%s", last_route_stop_reason);
        }
        else
            (void)STATUS_INFO("route status: %s", auto_route_step_name(auto_route_step));
        return;
    }
    const char *override_name = route_override_command_name(command);
    /* Local motion and duty commands use the console duties, not the Pi's. */
    if ((override_name != NULL) && (strcmp(override_name, "limit") != 0) &&
        (strcmp(override_name, "pi period") != 0) &&
        (strcmp(override_name, "p target") != 0) && (strcmp(override_name, "p gain") != 0))
        pi_duty_mask = 0U;
    if (!square_active && (auto_route_step != AUTO_ROUTE_IDLE))
    {
        /* Ignore UART noise and read-only queries while an onboard route runs. */
        if (override_name != NULL)
        {
            stop_auto_route("route cancelled by manual command; all wheels disabled");
            last_route_override_command = override_name;
        }
    }
    if ((tour_active != 0U) && (length > 0U))
    {
        /* With the cable unplugged a floating RX can deliver noise lines, and the
         * GUI sends its own sync commands: only an explicit stop ends the tour. */
        if (strcmp(command, "stop") == 0)
            stop_auto_route("route tour stopped by command; all wheels disabled");
        else
            (void)STATUS_WARN("line ignored during route tour; send 'route stop' or 'stop'");
        return;
    }

    if (execute_p_command(command) != 0)
    {
        /* P commands own the closed-loop state and may select P mode. */
    }
    else if (execute_pi_period_command(command) != 0)
    {
        /* The setting applies on the next fixed controller interval. */
    }
    else if (execute_limit_command(command) != 0)
    {
        /* A lower cap clamps the physical PWM immediately. */
    }
    else if (execute_duty_command(command) != 0)
    {
        /* Duty is applied by apply_motor_command() in this same app cycle. */
    }
    else if (strcmp(command, "start") == 0)
        report_robot_error("start", robot_start_rear_pair());
    else if (strcmp(command, "start left") == 0)
        report_robot_error("start left", robot_start_rear_left());
    else if (strcmp(command, "start right") == 0)
        report_robot_error("start right", robot_start_rear_right());
    else if (strcmp(command, "start front left") == 0)
        report_robot_error("start front left", robot_start_front_left());
    else if (strcmp(command, "start front right") == 0)
        report_robot_error("start front right", robot_start_front_right());
    else if (strcmp(command, "start group left") == 0)
        report_robot_error("start group left", robot_start_left_group());
    else if (strcmp(command, "start group right") == 0)
        report_robot_error("start group right", robot_start_right_group());
    else if ((strcmp(command, "forward") == 0) || (strcmp(command, "start all") == 0))
        report_robot_error("forward", robot_forward());
    else if (strcmp(command, "reverse") == 0)
        report_robot_error("reverse", robot_reverse());
    else if ((strcmp(command, "turn left") == 0) ||
             (strcmp(command, "turn right") == 0) ||
             (strcmp(command, "rotate left") == 0) ||
             (strcmp(command, "rotate right") == 0))
    {
        if (strcmp(command, "turn left") == 0)
            report_robot_error("turn left", robot_turn_left());
        else if (strcmp(command, "turn right") == 0)
            report_robot_error("turn right", robot_turn_right());
        else if (strcmp(command, "rotate left") == 0)
            report_robot_error("rotate left", robot_rotate_left());
        else
            report_robot_error("rotate right", robot_rotate_right());
    }
    else if (strcmp(command, "stop") == 0)
        report_robot_error("stop", robot_stop());
    else if (strcmp(command, "ramp stop") == 0)
        report_robot_error("ramp stop", robot_ramp_stop());
    else if (strcmp(command, "coast") == 0)
        report_robot_error("coast", robot_coast());
    else if (strcmp(command, "brake") == 0)
        report_robot_error("brake", robot_brake());
    else if ((strcmp(command, "help") == 0) || (strcmp(command, "?") == 0))
        print_help();
    else if (length > 0U)
    {
        /* No help here: if TX echoes into RX, the reply must not feed itself. */
        (void)STATUS_WARN("unknown command; type help");
    }
}

/* USART1 GUI receive: DMA circular producer, consumed in taskMotor. */
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *uart)
{
    if (uart == console_uart) ++console_rx_laps;
}

static void read_commands(uint32_t now_ms)
{
    uint32_t laps;
    uint32_t produced;
    uint16_t remaining;
    uint16_t position;

    if (console_uart->hdmarx == NULL) return;
    /* The full-transfer IRQ counts laps. A reload can precede its callback;
     * defer that short interval rather than reading a byte twice. */
    laps = console_rx_laps;
    remaining = (uint16_t)__HAL_DMA_GET_COUNTER(console_uart->hdmarx);
    if (laps != console_rx_laps) return;
    position = (remaining <= MOTOR_CONSOLE_RX_RING_SIZE)
        ? (uint16_t)((MOTOR_CONSOLE_RX_RING_SIZE - remaining) % MOTOR_CONSOLE_RX_RING_SIZE)
        : 0U;
    produced = laps * MOTOR_CONSOLE_RX_RING_SIZE + position;
    if ((int32_t)(produced - console_rx_consumed) < 0) return;
    if (produced - console_rx_consumed > MOTOR_CONSOLE_RX_RING_SIZE)
    {
        console_rx_consumed = produced;
        console_line_length = 0U;
        console_line_overflow = 0U;
        (void)STATUS_WARN("USART1 console RX overrun; discarded partial command");
        return;
    }

    for (uint32_t count = 0U;
         console_rx_consumed != produced && count < MOTOR_CONSOLE_RX_PER_STEP;
         ++count)
    {
        uint8_t character = console_rx_ring[console_rx_consumed % MOTOR_CONSOLE_RX_RING_SIZE];
        ++console_rx_consumed;

        if ((character == '\r') || (character == '\n'))
        {
            if ((console_line_overflow == 0U) && (console_line_length > 0U))
            {
                console_line[console_line_length] = '\0';
                execute_command(now_ms);
            }
            console_line_length = 0U;
            console_line_overflow = 0U;
        }
        else if ((character == 0x08U) || (character == 0x7FU))
        {
            if (console_line_length > 0U) --console_line_length;
        }
        else if ((character >= 0x20U) && (character <= 0x7EU))
        {
            if (console_line_length < (MOTOR_CONSOLE_LINE_SIZE - 1U))
                console_line[console_line_length++] = (char)character;
            else
                console_line_overflow = 1U;
        }
    }
}

static robot_result_t apply_motor_command(void)
{
    float fl = 0.0F, fr = 0.0F, rl = 0.0F, rr = 0.0F;
    motor_control_result_t motor_result;
    if (console_mode == MOTOR_CONSOLE_P_CONTROL)
    {
        const speed_controller_t *left;
        const speed_controller_t *right;
        if ((console_speed_controllers == 0) ||
            (speed_controller_is_enabled(console_speed_controllers) == 0))
        {
            console_mode = MOTOR_CONSOLE_STOPPED;
            (void)motor_control_stop_all();
            return ROBOT_ERROR_INVALID_STATE;
        }
        left = speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT);
        right = speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT);
        motor_result = motor_control_set_left_group(left->pwm_output, left->pwm_output);
        if (motor_result != MOTOR_CONTROL_OK)
            return robot_result_from_motor(motor_result);
        motor_result = motor_control_set_right_group(right->pwm_output, right->pwm_output);
        return robot_result_from_motor(motor_result);
    }
    if ((console_mode == MOTOR_CONSOLE_STOPPED) ||
        (console_mode == MOTOR_CONSOLE_RAMP_STOP) ||
        (console_mode == MOTOR_CONSOLE_COAST) ||
        (console_mode == MOTOR_CONSOLE_BRAKE)) return ROBOT_OK;
    if (console_mode == MOTOR_CONSOLE_REAR_BOTH)
    {
        rl = wheel_duty(MOTOR_REAR_LEFT);
        rr = wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_REAR_LEFT)
        rl = wheel_duty(MOTOR_REAR_LEFT);
    else if (console_mode == MOTOR_CONSOLE_REAR_RIGHT)
        rr = wheel_duty(MOTOR_REAR_RIGHT);
    else if (console_mode == MOTOR_CONSOLE_FRONT_LEFT)
        fl = wheel_duty(MOTOR_FRONT_LEFT);
    else if (console_mode == MOTOR_CONSOLE_FRONT_RIGHT)
        fr = wheel_duty(MOTOR_FRONT_RIGHT);
    else if (console_mode == MOTOR_CONSOLE_GROUP_LEFT)
    {
        fl = wheel_duty(MOTOR_FRONT_LEFT);
        rl = wheel_duty(MOTOR_REAR_LEFT);
    }
    else if (console_mode == MOTOR_CONSOLE_GROUP_RIGHT)
    {
        fr = wheel_duty(MOTOR_FRONT_RIGHT);
        rr = wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_ALL_FORWARD)
    {
        fl = wheel_duty(MOTOR_FRONT_LEFT); rl = wheel_duty(MOTOR_REAR_LEFT);
        fr = wheel_duty(MOTOR_FRONT_RIGHT); rr = wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_ALL_REVERSE)
    {
        fl = -wheel_duty(MOTOR_FRONT_LEFT); rl = -wheel_duty(MOTOR_REAR_LEFT);
        fr = -wheel_duty(MOTOR_FRONT_RIGHT); rr = -wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_TURN_LEFT)
    {
        fl = wheel_duty(MOTOR_FRONT_LEFT) * MOTOR_CONSOLE_TURN_INNER_SCALE;
        rl = wheel_duty(MOTOR_REAR_LEFT) * MOTOR_CONSOLE_TURN_INNER_SCALE;
        fr = wheel_duty(MOTOR_FRONT_RIGHT); rr = wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_TURN_RIGHT)
    {
        fl = wheel_duty(MOTOR_FRONT_LEFT); rl = wheel_duty(MOTOR_REAR_LEFT);
        fr = wheel_duty(MOTOR_FRONT_RIGHT) * MOTOR_CONSOLE_TURN_INNER_SCALE;
        rr = wheel_duty(MOTOR_REAR_RIGHT) * MOTOR_CONSOLE_TURN_INNER_SCALE;
    }
    else if (console_mode == MOTOR_CONSOLE_ROTATE_LEFT)
    {
        fl = -wheel_duty(MOTOR_FRONT_LEFT); rl = -wheel_duty(MOTOR_REAR_LEFT);
        fr = wheel_duty(MOTOR_FRONT_RIGHT); rr = wheel_duty(MOTOR_REAR_RIGHT);
    }
    else if (console_mode == MOTOR_CONSOLE_ROTATE_RIGHT)
    {
        if (auto_route_step == AUTO_ROUTE_SQUARE_ROTATE_RIGHT)
        {
            fl = SQUARE_ROUTE_TURN_DUTY;
            rl = SQUARE_ROUTE_TURN_DUTY;
            fr = -SQUARE_ROUTE_TURN_DUTY;
            rr = -SQUARE_ROUTE_TURN_DUTY;
        }
        else
        {
            fl = wheel_duty(MOTOR_FRONT_LEFT); rl = wheel_duty(MOTOR_REAR_LEFT);
            fr = -wheel_duty(MOTOR_FRONT_RIGHT); rr = -wheel_duty(MOTOR_REAR_RIGHT);
        }
    }
    else if (console_mode == MOTOR_CONSOLE_TOUR_OPEN)
    {
        /* Per-wheel calibration times the route's side command; 0 ramps to a stop. */
        fl = duty_front_left * tour_open_left; rl = duty_rear_left * tour_open_left;
        fr = duty_front_right * tour_open_right; rr = duty_rear_right * tour_open_right;
    }
    else
        return ROBOT_ERROR_INVALID_STATE;

    motor_result = motor_control_set_left_group(fl, rl);
    if (motor_result != MOTOR_CONTROL_OK)
        return robot_result_from_motor(motor_result);
    motor_result = motor_control_set_right_group(fr, rr);
    return robot_result_from_motor(motor_result);
}

static void report_encoder(uint32_t now_ms)
{
    int64_t left_total;
    int64_t right_total;
    int32_t left_period_counts;
    int32_t right_period_counts;
    uint32_t report_dt_ms;
    float report_dt_s;
    float left_rpm;
    float right_rpm;
    float left_rpm_ema;
    float right_rpm_ema;
    float left_rad_s;
    float right_rad_s;
    float left_rad_s_ema;
    float right_rad_s_ema;
    float left_speed_mps;
    float right_speed_mps;
    float left_speed_mps_ema;
    float right_speed_mps_ema;
    const speed_controller_t *left_controller;
    const speed_controller_t *right_controller;
    unsigned int p_enabled = 0U;
    long p_left_pwm_pct = 0L;
    long p_right_pwm_pct = 0L;

    if ((int32_t)(now_ms - next_report_ms) < 0) return;
    next_report_ms = now_ms + MOTOR_CONSOLE_REPORT_PERIOD_MS;

    /* Stream both rear encoders continuously, including while all motors are
     * stopped. This supports manual wheel rotation and keeps the GUI channels
     * live without requiring a motor command. */
    left_total = encoder_get_total_counts(MOTOR_REAR_LEFT);
    right_total = encoder_get_total_counts(MOTOR_REAR_RIGHT);
    left_period_counts = (int32_t)(left_total - previous_left_total);
    right_period_counts = (int32_t)(right_total - previous_right_total);

    report_dt_ms = (previous_report_ms != 0U)
        ? (uint32_t)(now_ms - previous_report_ms)
        : MOTOR_CONSOLE_REPORT_PERIOD_MS;
    if (report_dt_ms == 0U) report_dt_ms = MOTOR_CONSOLE_REPORT_PERIOD_MS;
    report_dt_s = (float)report_dt_ms * 0.001F;
    left_rpm = encoder_counts_to_rpm(MOTOR_REAR_LEFT, left_period_counts, report_dt_s);
    right_rpm = encoder_counts_to_rpm(MOTOR_REAR_RIGHT, right_period_counts, report_dt_s);
    left_rpm_ema = encoder_filter_rpm(MOTOR_REAR_LEFT, left_rpm);
    right_rpm_ema = encoder_filter_rpm(MOTOR_REAR_RIGHT, right_rpm);
    left_rad_s = encoder_rpm_to_rad_s(left_rpm);
    right_rad_s = encoder_rpm_to_rad_s(right_rpm);
    left_rad_s_ema = encoder_rpm_to_rad_s(left_rpm_ema);
    right_rad_s_ema = encoder_rpm_to_rad_s(right_rpm_ema);
    left_speed_mps = encoder_rpm_to_speed_mps(left_rpm);
    right_speed_mps = encoder_rpm_to_speed_mps(right_rpm);
    left_speed_mps_ema = encoder_rpm_to_speed_mps(left_rpm_ema);
    right_speed_mps_ema = encoder_rpm_to_speed_mps(right_rpm_ema);
    if (console_speed_controllers != 0)
    {
        left_controller = speed_controller_get(console_speed_controllers, SPEED_SIDE_LEFT);
        right_controller = speed_controller_get(console_speed_controllers, SPEED_SIDE_RIGHT);
        p_enabled = (unsigned int)speed_controller_is_enabled(console_speed_controllers);
        p_left_pwm_pct = scaled_long(left_controller->pwm_output, 100.0F);
        p_right_pwm_pct = scaled_long(right_controller->pwm_output, 100.0F);
    }

    previous_left_total = left_total;
    previous_right_total = right_total;
    previous_report_ms = now_ms;
    if (!encoder_log_enabled) return;
    (void)STATUS_INFO(
        "encoder rear: RL total=%ld, period=%ld, rpm_x100=%ld, rpm_ema_x100=%ld, "
        "rad_s_x1000=%ld, rad_s_ema_x1000=%ld, speed_mm_s=%ld, speed_ema_mm_s=%ld, "
        "p_enabled=%u,p_l_pwm_pct=%ld,p_r_pwm_pct=%ld; "
        "RR total=%ld, period=%ld, rpm_x100=%ld, rpm_ema_x100=%ld, "
        "rad_s_x1000=%ld, rad_s_ema_x1000=%ld, speed_mm_s=%ld, speed_ema_mm_s=%ld",
        (long)left_total, (long)left_period_counts,
        scaled_long(left_rpm, 100.0F), scaled_long(left_rpm_ema, 100.0F),
        scaled_long(left_rad_s, 1000.0F), scaled_long(left_rad_s_ema, 1000.0F),
        scaled_long(left_speed_mps, 1000.0F), scaled_long(left_speed_mps_ema, 1000.0F),
        p_enabled, p_left_pwm_pct, p_right_pwm_pct,
        (long)right_total, (long)right_period_counts,
        scaled_long(right_rpm, 100.0F), scaled_long(right_rpm_ema, 100.0F),
        scaled_long(right_rad_s, 1000.0F), scaled_long(right_rad_s_ema, 1000.0F),
        scaled_long(right_speed_mps, 1000.0F), scaled_long(right_speed_mps_ema, 1000.0F));
}

void motor_console_init(UART_HandleTypeDef *uart)
{
    motion_initialized = 0U;
    console_uart = uart;
    console_mode = MOTOR_CONSOLE_STOPPED;
    duty_front_left = MOTOR_CONSOLE_DUTY_FRONT_LEFT;
    duty_front_right = MOTOR_CONSOLE_DUTY_FRONT_RIGHT;
    duty_rear_left = MOTOR_CONSOLE_DUTY_REAR_LEFT;
    duty_rear_right = MOTOR_CONSOLE_DUTY_REAR_RIGHT;
    console_line_length = 0U;
    console_line_overflow = 0U;
    console_rx_laps = 0U;
    console_rx_consumed = 0U;
    next_report_ms = 0U;
    previous_report_ms = 0U;
    auto_route_step = AUTO_ROUTE_IDLE;
    auto_route_deadline_ms = 0U;
    square_route_turn_ms = 0U;
    pi_duty_mask = 0U;
    square_route_side = 0U;
    last_route_stop_reason = "none";
    last_route_override_command = NULL;
    tour_active = 0U;
    tour_loop = 0U;
    tour_shape = TOUR_SHAPE_TOUR;
    tour_open_left = 0.0F;
    tour_open_right = 0.0F;
    tour_length = 0U;
    tour_defaults();
    motion_initialized = 1U;
    if (HAL_UART_Receive_DMA(console_uart, console_rx_ring,
                             MOTOR_CONSOLE_RX_RING_SIZE) == HAL_OK)
        __HAL_DMA_DISABLE_IT(console_uart->hdmarx, DMA_IT_HT);
    else
        (void)STATUS_WARN("USART1 console RX DMA start failed");
    (void)STATUS_INFO("motor console ready; type help");
}

void motor_console_set_speed_controllers(speed_controller_pair_t *controllers)
{
    console_speed_controllers = controllers;
}

void motor_console_process(uint32_t now_ms)
{
    robot_result_t motion_result;
    if (console_uart == NULL) return;

    read_commands(now_ms);
    if ((auto_route_step != AUTO_ROUTE_IDLE) && !motor_control_is_enabled())
    {
        stop_auto_route("route aborted: motor disabled; all wheels stopped");
    }
    update_auto_route(now_ms);
    update_tour(now_ms);
    if ((console_mode != MOTOR_CONSOLE_STOPPED) &&
        (console_mode != MOTOR_CONSOLE_RAMP_STOP) &&
        !motor_control_is_enabled())
    {
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)STATUS_WARN("motor disabled; command state reset");
    }
    motion_result = apply_motor_command();
    if (motion_result != ROBOT_OK)
    {
        (void)STATUS_WARN("motion update failed: %s",
                                robot_result_name(motion_result));
        auto_route_step = AUTO_ROUTE_IDLE;
        last_route_stop_reason = "motion update failed";
        last_route_override_command = NULL;
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)motor_control_stop_all();
    }
    if ((console_mode == MOTOR_CONSOLE_RAMP_STOP) && motor_control_is_idle())
    {
        motor_control_result_t coast_result = motor_control_coast_all();
        if (coast_result == MOTOR_CONTROL_OK)
        {
            console_mode = MOTOR_CONSOLE_COAST;
            (void)STATUS_INFO("ramp stop complete; coast");
        }
        else
        {
            console_mode = MOTOR_CONSOLE_STOPPED;
            (void)motor_control_stop_all();
            (void)STATUS_WARN("ramp stop coast failed: %s",
                                    motor_control_result_name(coast_result));
        }
    }
    report_encoder(now_ms);
}
