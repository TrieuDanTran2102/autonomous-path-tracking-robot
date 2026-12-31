#ifndef SPEED_CONTROLLER_H
#define SPEED_CONTROLLER_H

#include "motor_control.h"
#include <stdint.h>

#define SPEED_CONTROLLER_DEFAULT_PERIOD_MS 10U
#define SPEED_CONTROLLER_MIN_PERIOD_MS     10U
#define SPEED_CONTROLLER_MAX_PERIOD_MS    100U
/* 0.008 could not rotate the 4-wheel car in place on the floor (bench 27/12). */
#define SPEED_CONTROLLER_DEFAULT_KP         0.020F
#define SPEED_CONTROLLER_MAX_KP             0.050F
/* UART 0x73 carries Kp x 10000, e.g. 200 = 0.0200. */
#define SPEED_CONTROLLER_KP_UART_SCALE  10000.0F
#define SPEED_CONTROLLER_MAX_TARGET_RPM   500.0F

typedef enum
{
    SPEED_SIDE_LEFT = 0,
    SPEED_SIDE_RIGHT,
    SPEED_SIDE_COUNT
} speed_side_t;

/* One independent speed-loop state per side. The rear motor supplies the
 * encoder feedback; both motors on the side receive the same P output.
 */
typedef struct
{
    motor_id_t front_motor;
    motor_id_t rear_motor;
    motor_id_t encoder_motor;
    float target_rpm;
    float measured_rpm;
    float kp;
    float integral;
    float pwm_output;
} speed_controller_t;

typedef struct
{
    speed_controller_t left;
    speed_controller_t right;
    uint32_t period_ms;
    uint32_t last_update_ms;
    uint8_t schedule_started;
    uint8_t enabled;
} speed_controller_pair_t;

void speed_controller_pair_init(speed_controller_pair_t *pair);
const speed_controller_t *speed_controller_get(const speed_controller_pair_t *pair,
                                               speed_side_t side);
/* Returns -1 for a null pair, invalid side, or non-finite value. */
int speed_controller_set_target(speed_controller_pair_t *pair, speed_side_t side,
                                float target_rpm);
int speed_controller_set_feedback(speed_controller_pair_t *pair, speed_side_t side,
                                  float measured_rpm);
/* Proportional gain in normalized-PWM per RPM. It is intentionally bounded
 * so a malformed UART command cannot create an unreasonably sharp response.
 */
int speed_controller_set_kp(speed_controller_pair_t *pair, speed_side_t side, float kp);
/* Enable starts from a zero PWM output. Disabling clears outputs but keeps
 * target and gain so they can be inspected or changed before the next test.
 */
void speed_controller_set_enabled(speed_controller_pair_t *pair, int enabled);
int speed_controller_is_enabled(const speed_controller_pair_t *pair);
/* The future PI loop runs at this fixed period. The current open-loop motor
 * commands are intentionally unaffected until PI output is implemented. */
int speed_controller_set_period_ms(speed_controller_pair_t *pair, uint32_t period_ms);
uint32_t speed_controller_get_period_ms(const speed_controller_pair_t *pair);
void speed_controller_start(speed_controller_pair_t *pair, uint32_t now_ms);
/* Returns 1 once per configured PI period, otherwise 0. */
int speed_controller_update_due(speed_controller_pair_t *pair, uint32_t now_ms);
/* Calculate pwm_output = clamp(kp * (target_rpm - measured_rpm), -1, 1)
 * for each side. It does not write the motor driver itself.
 */
int speed_controller_update_p(speed_controller_pair_t *pair);
/* Reset dynamic values on one side, preserving its motor/encoder mapping. */
int speed_controller_reset(speed_controller_pair_t *pair, speed_side_t side);

#endif
