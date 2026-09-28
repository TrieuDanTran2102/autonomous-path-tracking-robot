#include "pure_pursuit.h"

int pure_pursuit_compute(const pure_pursuit_config_t *config,
                         const robot_pose_t *pose,
                         const robot_waypoint_t *path,
                         size_t path_length,
                         robot_velocity_t *command)
{
    (void)config;
    (void)pose;
    (void)path;
    (void)path_length;
    if (command != 0)
    {
        command->linear_mps = 0.0F;
        command->angular_radps = 0.0F;
    }
    /* TODO: select lookahead point and calculate curvature. */
    return -1;
}
