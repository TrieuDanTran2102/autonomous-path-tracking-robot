#ifndef PURE_PURSUIT_H
#define PURE_PURSUIT_H

#include <stddef.h>
#include "robot_types.h"

typedef struct
{
    float lookahead_m;
    float goal_tolerance_m;
    float max_linear_mps;
    float max_angular_radps;
} pure_pursuit_config_t;

int pure_pursuit_compute(const pure_pursuit_config_t *config,
                         const robot_pose_t *pose,
                         const robot_waypoint_t *path,
                         size_t path_length,
                         robot_velocity_t *command);

#endif
