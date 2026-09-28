#ifndef TOF_MANAGER_H
#define TOF_MANAGER_H

#include <stdint.h>

typedef enum
{
    TOF_LEFT = 0,
    TOF_CENTER,
    TOF_RIGHT,
    TOF_COUNT
} tof_id_t;

void tof_manager_init(void);
void tof_manager_update(void);
uint16_t tof_manager_get_distance_mm(tof_id_t sensor);
int tof_manager_is_obstacle_detected(void);

#endif
