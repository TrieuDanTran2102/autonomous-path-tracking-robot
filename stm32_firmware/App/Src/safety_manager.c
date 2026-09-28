#include "safety_manager.h"

void safety_manager_init(void) { /* TODO: initialize safe state and watchdog policy. */ }
void safety_manager_update(uint32_t now_ms) { (void)now_ms; /* TODO: evaluate all safety inputs. */ }
safety_state_t safety_manager_get_state(void) { return SAFETY_ESTOP; }
