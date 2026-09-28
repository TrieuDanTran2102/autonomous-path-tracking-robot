#ifndef ROBOT_TYPES_H
#define ROBOT_TYPES_H

#include <stdint.h>

typedef struct
{
    float x_m;
    float y_m;
    float heading_rad;
    uint32_t timestamp_ms;
} robot_pose_t;

typedef struct
{
    float linear_mps;
    float angular_radps;
} robot_velocity_t;

typedef struct
{
    float x_m;
    float y_m;
    float target_speed_mps;
} robot_waypoint_t;

#endif
