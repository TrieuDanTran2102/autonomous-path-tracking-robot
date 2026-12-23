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

typedef enum {
    TOF_READING_DISABLED = 0, TOF_READING_STARTING, TOF_READING_OK,
    TOF_READING_RANGE_BAD, TOF_READING_NO_DATA, TOF_READING_STALE,
    TOF_READING_I2C_ERROR, TOF_READING_BAD_ID, TOF_READING_INIT_ERROR
} tof_reading_status_t;

void tof_manager_init(void);
void tof_manager_update(void);
uint16_t tof_manager_get_distance_mm(tof_id_t sensor);
int tof_manager_is_obstacle_detected(void);
tof_reading_status_t tof_manager_get_status(tof_id_t sensor);

#endif
