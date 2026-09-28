#include "tof_manager.h"

void tof_manager_init(void) { /* TODO: assign XSHUT addresses and initialize sensors. */ }
void tof_manager_update(void) { /* TODO: read, validate and filter distance samples. */ }
uint16_t tof_manager_get_distance_mm(tof_id_t sensor) { (void)sensor; return UINT16_MAX; }
int tof_manager_is_obstacle_detected(void) { return 0; }
