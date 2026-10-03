#ifndef PID_CONTROLLER_H
#define PID_CONTROLLER_H

typedef struct
{
    float kp;
    float ki;
    float kd;
    float integrator;
    float previous_error;
    float output_min;
    float output_max;
} pid_controller_t;

void pid_controller_reset(pid_controller_t *pid);
float pid_controller_update(pid_controller_t *pid, float setpoint, float measurement, float dt_s);

#endif
