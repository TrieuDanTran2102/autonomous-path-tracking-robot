#ifndef TOF_MANAGER_H
#define TOF_MANAGER_H

#include "vl53l1x_bench.h"
#include <stdint.h>

#define TOF_MAX_SENSORS 3U
#define TOF_STOP_MM 300U   /* Bench default only; must be validated on the robot. */
#define TOF_STALE_MS 500U
#define TOF_SAMPLE_TIMEOUT_MS 350U

typedef enum {
  TOF_DISABLED = 0, TOF_STARTING, TOF_OK, TOF_RANGE_BAD,
  TOF_NO_DATA, TOF_STALE, TOF_I2C_ERROR, TOF_BAD_ID, TOF_INIT_ERROR
} TofStatus;

typedef struct {
  uint8_t address7;
  uint16_t model_id;
  uint16_t raw_mm;
  uint16_t filtered_mm;
  uint8_t range_status_raw;
  TofStatus status;
  uint32_t last_valid_ms;
  uint32_t i2c_errors;
  uint8_t valid_samples;
} TofReading;

typedef struct {
  uint8_t active_count;
  uint8_t stop;
  TofReading sensor[TOF_MAX_SENSORS];
} TofSnapshot;

typedef struct {
  Vl53Bus bus;
  void *xshut_context;
  void (*xshut)(void *context, uint8_t index, uint8_t enabled);
  TofReading sensor[TOF_MAX_SENSORS];
  uint16_t history[TOF_MAX_SENSORS][3];
  uint32_t next_check_ms[TOF_MAX_SENSORS];
  uint32_t run_start_ms[TOF_MAX_SENSORS];
  uint32_t state_ms;
  uint32_t phase_ms;
  uint8_t active_count;
  uint8_t setup_index;
  uint8_t init_step;
  uint8_t next_sensor;
  uint8_t phase[TOF_MAX_SENSORS];
  uint8_t state;
  uint8_t failure_state;
  uint8_t boot_read_ok;
} TofManager;

void TofManager_Init(TofManager *manager, const Vl53Bus *bus,
                     void (*xshut)(void *, uint8_t, uint8_t),
                     void *xshut_context, uint8_t active_count, uint32_t now_ms);
/* One bounded I2C operation at most per call; never sleeps or waits for data. */
void TofManager_Poll(TofManager *manager, uint32_t now_ms);
void TofManager_Snapshot(const TofManager *manager, uint32_t now_ms,
                         TofSnapshot *snapshot);
const char *TofManager_StatusName(TofStatus status);
const char *TofManager_StageName(const TofManager *manager);

#endif
