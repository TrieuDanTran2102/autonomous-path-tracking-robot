#ifndef SAFETY_MANAGER_H
#define SAFETY_MANAGER_H

#include <stdint.h>

typedef enum
{
    SAFETY_OK = 0,
    SAFETY_ESTOP,
    SAFETY_COMMUNICATION_TIMEOUT,
    SAFETY_POSE_TIMEOUT,
    SAFETY_OBSTACLE,
    SAFETY_SENSOR_FAULT
} safety_state_t;

void safety_manager_init(void);
void safety_manager_update(uint32_t now_ms);
safety_state_t safety_manager_get_state(void);

#endif
