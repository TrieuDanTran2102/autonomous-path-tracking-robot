#include "pid_controller.h"

static float clampf(float value, float minimum, float maximum)
{
    if (value < minimum) return minimum;
    if (value > maximum) return maximum;
    return value;
}

void pid_controller_reset(pid_controller_t *pid)
{
    if (pid == 0) return;
    pid->integrator = 0.0F;
    pid->previous_error = 0.0F;
}

float pid_controller_update(pid_controller_t *pid, float setpoint, float measurement, float dt_s)
{
    float error;
    float derivative;
    float output;

    if ((pid == 0) || (dt_s <= 0.0F)) return 0.0F;

    error = setpoint - measurement;
    pid->integrator += error * dt_s;
    derivative = (error - pid->previous_error) / dt_s;
    output = (pid->kp * error) + (pid->ki * pid->integrator) + (pid->kd * derivative);
    pid->previous_error = error;

    return clampf(output, pid->output_min, pid->output_max);
}
