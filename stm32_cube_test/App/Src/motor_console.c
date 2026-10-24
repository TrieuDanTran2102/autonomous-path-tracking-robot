#include "motor_console.h"

#include "debug_log.h"
#include "encoder.h"
#include "motor_control.h"

#include <stdlib.h>
#include <string.h>

#define MOTOR_CONSOLE_LINE_SIZE       32U
#define MOTOR_CONSOLE_RX_PER_STEP     16U
#define MOTOR_CONSOLE_REPORT_PERIOD_MS 100U
#define MOTOR_CONSOLE_TURN_INNER_SCALE  0.80F

/*
 * Per-wheel open-loop calibration.  Change only these values while testing
 * until the wheels have approximately the same physical speed.  The left
 * rear wheel currently appears faster, so it starts at a lower duty.
 */
#define MOTOR_CONSOLE_DUTY_FRONT_LEFT   0.96F
#define MOTOR_CONSOLE_DUTY_FRONT_RIGHT  1.00F
#define MOTOR_CONSOLE_DUTY_REAR_LEFT    0.97F
#define MOTOR_CONSOLE_DUTY_REAR_RIGHT   0.98F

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
    MOTOR_CONSOLE_RAMP_STOP,
    MOTOR_CONSOLE_COAST,
    MOTOR_CONSOLE_BRAKE
} motor_console_mode_t;

static UART_HandleTypeDef *console_uart;
static speed_controller_pair_t *console_speed_controllers;
static motor_console_mode_t console_mode;
static char console_line[MOTOR_CONSOLE_LINE_SIZE];
static uint32_t console_line_length;
static uint32_t next_report_ms;
static uint32_t previous_report_ms;
static int64_t previous_left_total;
static int64_t previous_right_total;
static float duty_front_left;
static float duty_front_right;
static float duty_rear_left;
static float duty_rear_right;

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
    (void)DEBUG_LOG_INFO(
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
    (void)DEBUG_LOG_INFO(
        "commands: start | start left | start right | start front left | start front right");
    (void)DEBUG_LOG_INFO(
        "groups: start group left | start group right | forward | reverse | stop | duty | help");
    (void)DEBUG_LOG_INFO(
        "maneuvers: turn left | turn right | rotate left | rotate right");
    (void)DEBUG_LOG_INFO(
        "set duty: duty fl 0..100 | duty fr 0..100 | duty rl 0..100 | duty rr 0..100");
    (void)DEBUG_LOG_INFO(
        "safety/test: stop (immediate sleep) | ramp stop | coast | brake | limit 0..100 | limit");
    (void)DEBUG_LOG_INFO(
        "PI timing: pi period | pi period 10..100 (milliseconds)");
}

static void start_mode(motor_console_mode_t mode, uint32_t now_ms)
{
    /* Clear a prior command before enabling the requested wheel(s). */
    motor_control_enable();
    console_mode = mode;
    reset_report_baseline(now_ms);

    if (mode == MOTOR_CONSOLE_REAR_BOTH)
        (void)DEBUG_LOG_INFO("command accepted: start (RL=%lu%%, RR=%lu%%)",
                             duty_percent(duty_rear_left), duty_percent(duty_rear_right));
    else if (mode == MOTOR_CONSOLE_REAR_LEFT)
        (void)DEBUG_LOG_INFO("command accepted: start left, duty=%lu%%",
                             duty_percent(duty_rear_left));
    else if (mode == MOTOR_CONSOLE_REAR_RIGHT)
        (void)DEBUG_LOG_INFO("command accepted: start right, duty=%lu%%",
                             duty_percent(duty_rear_right));
    else if (mode == MOTOR_CONSOLE_FRONT_LEFT)
        (void)DEBUG_LOG_INFO("command accepted: start front left, duty=%lu%% (no encoder)",
                             duty_percent(duty_front_left));
    else if (mode == MOTOR_CONSOLE_FRONT_RIGHT)
        (void)DEBUG_LOG_INFO("command accepted: start front right, duty=%lu%% (no encoder)",
                             duty_percent(duty_front_right));
    else if (mode == MOTOR_CONSOLE_GROUP_LEFT)
        (void)DEBUG_LOG_INFO("command accepted: start group left (FL=%lu%%, RL=%lu%%)",
                             duty_percent(duty_front_left), duty_percent(duty_rear_left));
    else if (mode == MOTOR_CONSOLE_GROUP_RIGHT)
        (void)DEBUG_LOG_INFO("command accepted: start group right (FR=%lu%%, RR=%lu%%)",
                             duty_percent(duty_front_right), duty_percent(duty_rear_right));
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
        (void)DEBUG_LOG_WARNING("invalid duty wheel; use fl, fr, rl, or rr");
        return 1;
    }

    percent = strtoul(value_text, &end, 10);
    if ((end == value_text) || (*end != '\0') || (percent > 100UL))
    {
        (void)DEBUG_LOG_WARNING("invalid duty value; use an integer from 0 to 100");
        return 1;
    }

    *target = (float)percent * 0.01F;
    (void)DEBUG_LOG_INFO("duty updated: %c%c=%lu%%",
                         wheel[0], wheel[1], percent);
    return 1;
}

static int execute_limit_command(const char *command)
{
    char *end;
    unsigned long percent;
    if (strcmp(command, "limit") == 0)
    {
        (void)DEBUG_LOG_INFO("limit: %lu%%",
                             duty_percent(motor_control_get_test_pwm_limit()));
        return 1;
    }
    if (strncmp(command, "limit ", 6U) != 0) return 0;
    percent = strtoul(command + 6U, &end, 10);
    if ((end == command + 6U) || (*end != '\0') || (percent > 100UL) ||
        (motor_control_set_test_pwm_limit((float)percent * 0.01F) != 0))
    {
        (void)DEBUG_LOG_WARNING("invalid PWM limit; use 0..100");
        return 1;
    }
    (void)DEBUG_LOG_INFO("limit updated: %lu%%", percent);
    return 1;
}

static int execute_pi_period_command(const char *command)
{
    char *end;
    unsigned long period_ms;
    if (strcmp(command, "pi period") == 0)
    {
        if (console_speed_controllers == 0)
            (void)DEBUG_LOG_WARNING("PI controller is not initialized");
        else
            (void)DEBUG_LOG_INFO("pi period: %lu ms",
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
        (void)DEBUG_LOG_WARNING("invalid PI period; use an integer from 10 to 100 ms");
        return 1;
    }
    (void)DEBUG_LOG_INFO("pi period updated: %lu ms", period_ms);
    return 1;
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

    if (execute_pi_period_command(command) != 0)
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
        start_mode(MOTOR_CONSOLE_REAR_BOTH, now_ms);
    else if (strcmp(command, "start left") == 0)
        start_mode(MOTOR_CONSOLE_REAR_LEFT, now_ms);
    else if (strcmp(command, "start right") == 0)
        start_mode(MOTOR_CONSOLE_REAR_RIGHT, now_ms);
    else if (strcmp(command, "start front left") == 0)
        start_mode(MOTOR_CONSOLE_FRONT_LEFT, now_ms);
    else if (strcmp(command, "start front right") == 0)
        start_mode(MOTOR_CONSOLE_FRONT_RIGHT, now_ms);
    else if (strcmp(command, "start group left") == 0)
        start_mode(MOTOR_CONSOLE_GROUP_LEFT, now_ms);
    else if (strcmp(command, "start group right") == 0)
        start_mode(MOTOR_CONSOLE_GROUP_RIGHT, now_ms);
    else if ((strcmp(command, "forward") == 0) || (strcmp(command, "start all") == 0))
    {
        motor_control_enable();
        console_mode = MOTOR_CONSOLE_ALL_FORWARD;
        reset_report_baseline(now_ms);
        (void)DEBUG_LOG_INFO(
            "command accepted: forward; FL=%lu%%, FR=%lu%%, RL=%lu%%, RR=%lu%%",
            duty_percent(duty_front_left), duty_percent(duty_front_right),
            duty_percent(duty_rear_left), duty_percent(duty_rear_right));
    }
    else if (strcmp(command, "reverse") == 0)
    {
        motor_control_enable();
        console_mode = MOTOR_CONSOLE_ALL_REVERSE;
        reset_report_baseline(now_ms);
        (void)DEBUG_LOG_INFO(
            "command accepted: reverse; FL=%lu%%, FR=%lu%%, RL=%lu%%, RR=%lu%%",
            duty_percent(duty_front_left), duty_percent(duty_front_right),
            duty_percent(duty_rear_left), duty_percent(duty_rear_right));
    }
    else if ((strcmp(command, "turn left") == 0) ||
             (strcmp(command, "turn right") == 0) ||
             (strcmp(command, "rotate left") == 0) ||
             (strcmp(command, "rotate right") == 0))
    {
        if (strcmp(command, "turn left") == 0)
            console_mode = MOTOR_CONSOLE_TURN_LEFT;
        else if (strcmp(command, "turn right") == 0)
            console_mode = MOTOR_CONSOLE_TURN_RIGHT;
        else if (strcmp(command, "rotate left") == 0)
            console_mode = MOTOR_CONSOLE_ROTATE_LEFT;
        else
            console_mode = MOTOR_CONSOLE_ROTATE_RIGHT;

        motor_control_enable();
        reset_report_baseline(now_ms);
        (void)DEBUG_LOG_INFO("command accepted: %s", command);
    }
    else if (strcmp(command, "stop") == 0)
    {
        motor_control_stop_all();
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)DEBUG_LOG_INFO("command accepted: stop; all wheels disabled");
    }
    else if (strcmp(command, "ramp stop") == 0)
    {
        console_mode = MOTOR_CONSOLE_RAMP_STOP;
        motor_control_set_left_group(0.0F, 0.0F);
        motor_control_set_right_group(0.0F, 0.0F);
        (void)DEBUG_LOG_INFO("command accepted: ramp stop");
    }
    else if (strcmp(command, "coast") == 0)
    {
        motor_control_coast_all();
        console_mode = MOTOR_CONSOLE_COAST;
        (void)DEBUG_LOG_INFO("command accepted: coast");
    }
    else if (strcmp(command, "brake") == 0)
    {
        motor_control_brake_all();
        console_mode = MOTOR_CONSOLE_BRAKE;
        (void)DEBUG_LOG_INFO("command accepted: brake");
    }
    else if ((strcmp(command, "help") == 0) || (strcmp(command, "?") == 0))
        print_help();
    else if (length > 0U)
    {
        (void)DEBUG_LOG_WARNING("unknown command: %s", command);
        print_help();
    }
}

static void read_commands(uint32_t now_ms)
{
    uint8_t character;

    for (uint32_t count = 0U; count < MOTOR_CONSOLE_RX_PER_STEP; ++count)
    {
        if (HAL_UART_Receive(console_uart, &character, 1U, 0U) != HAL_OK) return;

        if ((character == '\r') || (character == '\n'))
        {
            if (console_line_length > 0U)
            {
                console_line[console_line_length] = '\0';
                execute_command(now_ms);
                console_line_length = 0U;
            }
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
                console_line_length = 0U;
        }
    }
}

static void apply_motor_command(void)
{
    float fl = 0.0F, fr = 0.0F, rl = 0.0F, rr = 0.0F;
    if ((console_mode == MOTOR_CONSOLE_STOPPED) ||
        (console_mode == MOTOR_CONSOLE_RAMP_STOP) ||
        (console_mode == MOTOR_CONSOLE_COAST) ||
        (console_mode == MOTOR_CONSOLE_BRAKE)) return;
    if (console_mode == MOTOR_CONSOLE_REAR_BOTH)
    {
        rl = duty_rear_left;
        rr = duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_REAR_LEFT)
        rl = duty_rear_left;
    else if (console_mode == MOTOR_CONSOLE_REAR_RIGHT)
        rr = duty_rear_right;
    else if (console_mode == MOTOR_CONSOLE_FRONT_LEFT)
        fl = duty_front_left;
    else if (console_mode == MOTOR_CONSOLE_FRONT_RIGHT)
        fr = duty_front_right;
    else if (console_mode == MOTOR_CONSOLE_GROUP_LEFT)
    {
        fl = duty_front_left;
        rl = duty_rear_left;
    }
    else if (console_mode == MOTOR_CONSOLE_GROUP_RIGHT)
    {
        fr = duty_front_right;
        rr = duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_ALL_FORWARD)
    {
        fl = duty_front_left; rl = duty_rear_left;
        fr = duty_front_right; rr = duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_ALL_REVERSE)
    {
        fl = -duty_front_left; rl = -duty_rear_left;
        fr = -duty_front_right; rr = -duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_TURN_LEFT)
    {
        fl = duty_front_left * MOTOR_CONSOLE_TURN_INNER_SCALE;
        rl = duty_rear_left * MOTOR_CONSOLE_TURN_INNER_SCALE;
        fr = duty_front_right; rr = duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_TURN_RIGHT)
    {
        fl = duty_front_left; rl = duty_rear_left;
        fr = duty_front_right * MOTOR_CONSOLE_TURN_INNER_SCALE;
        rr = duty_rear_right * MOTOR_CONSOLE_TURN_INNER_SCALE;
    }
    else if (console_mode == MOTOR_CONSOLE_ROTATE_LEFT)
    {
        fl = -duty_front_left; rl = -duty_rear_left;
        fr = duty_front_right; rr = duty_rear_right;
    }
    else if (console_mode == MOTOR_CONSOLE_ROTATE_RIGHT)
    {
        fl = duty_front_left; rl = duty_rear_left;
        fr = -duty_front_right; rr = -duty_rear_right;
    }
    motor_control_set_left_group(fl, rl);
    motor_control_set_right_group(fr, rr);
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

    previous_left_total = left_total;
    previous_right_total = right_total;
    previous_report_ms = now_ms;
    (void)DEBUG_LOG_INFO(
        "encoder rear: RL total=%ld, period=%ld, rpm_x100=%ld, rpm_ema_x100=%ld, "
        "rad_s_x1000=%ld, rad_s_ema_x1000=%ld, speed_mm_s=%ld, speed_ema_mm_s=%ld; "
        "RR total=%ld, period=%ld, rpm_x100=%ld, rpm_ema_x100=%ld, "
        "rad_s_x1000=%ld, rad_s_ema_x1000=%ld, speed_mm_s=%ld, speed_ema_mm_s=%ld",
        (long)left_total, (long)left_period_counts,
        scaled_long(left_rpm, 100.0F), scaled_long(left_rpm_ema, 100.0F),
        scaled_long(left_rad_s, 1000.0F), scaled_long(left_rad_s_ema, 1000.0F),
        scaled_long(left_speed_mps, 1000.0F), scaled_long(left_speed_mps_ema, 1000.0F),
        (long)right_total, (long)right_period_counts,
        scaled_long(right_rpm, 100.0F), scaled_long(right_rpm_ema, 100.0F),
        scaled_long(right_rad_s, 1000.0F), scaled_long(right_rad_s_ema, 1000.0F),
        scaled_long(right_speed_mps, 1000.0F), scaled_long(right_speed_mps_ema, 1000.0F));
}

void motor_console_init(UART_HandleTypeDef *uart)
{
    console_uart = uart;
    console_mode = MOTOR_CONSOLE_STOPPED;
    duty_front_left = MOTOR_CONSOLE_DUTY_FRONT_LEFT;
    duty_front_right = MOTOR_CONSOLE_DUTY_FRONT_RIGHT;
    duty_rear_left = MOTOR_CONSOLE_DUTY_REAR_LEFT;
    duty_rear_right = MOTOR_CONSOLE_DUTY_REAR_RIGHT;
    console_line_length = 0U;
    next_report_ms = 0U;
    previous_report_ms = 0U;
    (void)DEBUG_LOG_INFO("motor console ready; type help");
}

void motor_console_set_speed_controllers(speed_controller_pair_t *controllers)
{
    console_speed_controllers = controllers;
}

void motor_console_process(uint32_t now_ms)
{
    if (console_uart == NULL) return;

    read_commands(now_ms);
    if ((console_mode != MOTOR_CONSOLE_STOPPED) &&
        (console_mode != MOTOR_CONSOLE_RAMP_STOP) &&
        !motor_control_is_enabled())
    {
        console_mode = MOTOR_CONSOLE_STOPPED;
        (void)DEBUG_LOG_WARNING("motor disabled; command state reset");
    }
    apply_motor_command();
    if ((console_mode == MOTOR_CONSOLE_RAMP_STOP) && motor_control_is_idle())
    {
        motor_control_coast_all();
        console_mode = MOTOR_CONSOLE_COAST;
        (void)DEBUG_LOG_INFO("ramp stop complete; coast");
    }
    report_encoder(now_ms);
}
