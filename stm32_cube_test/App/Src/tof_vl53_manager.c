#include "tof_vl53_manager.h"
#include <string.h>

enum {
  S_HOLD = 0, S_RELEASE_WAIT, S_BOOT, S_ID, S_ADDRESS, S_INIT,
  S_CAL_START, S_CAL_READY, S_CAL_CLEAR, S_CAL_STOP, S_CAL_FINISH0,
  S_CAL_FINISH1, S_START, S_RUN, S_ERROR
};
enum { P_READY = 0, P_STATUS, P_DISTANCE, P_CLEAR };

static int elapsed(uint32_t now, uint32_t since, uint32_t duration) {
  return (uint32_t)(now - since) >= duration;
}

static uint16_t filtered(const uint16_t samples[3], uint8_t count) {
  uint16_t a = samples[0], b = samples[1], c = samples[2], t;
  if (count == 1U) return a;
  if (count == 2U) return (uint16_t)(((uint32_t)a + b) / 2U);
  if (a > b) { t = a; a = b; b = t; }
  if (b > c) { t = b; b = c; c = t; }
  if (a > b) b = a;
  return b;
}

static void setup_failed(TofVl53Manager *m, TofStatus status) {
  m->sensor[m->setup_index].status = status;
  if (status == TOF_I2C_ERROR || status == TOF_INIT_ERROR)
    ++m->sensor[m->setup_index].i2c_errors;
  m->failure_state = m->state;
  m->state = S_ERROR;
  /* A still-default-address sensor must not be left powered on the shared bus. */
  for (uint8_t i = 0U; i < m->active_count; ++i)
    m->xshut(m->xshut_context, i, 0U);
}

static void io_failed(TofVl53Manager *m, uint8_t index, uint32_t now) {
  TofReading *r = &m->sensor[index];
  ++r->i2c_errors;
  r->status = TOF_I2C_ERROR;
  m->phase[index] = P_READY;
  m->next_check_ms[index] = now + 50U;
}

void TofVl53Manager_Init(TofVl53Manager *m, const Vl53Bus *bus,
                     void (*xshut)(void *, uint8_t, uint8_t),
                     void *xshut_context, uint8_t active_count, uint32_t now) {
  memset(m, 0, sizeof(*m));
  m->bus = *bus;
  m->xshut = xshut;
  m->xshut_context = xshut_context;
  m->active_count = active_count <= TOF_MAX_SENSORS ? active_count : 0U;
  m->state_ms = now;
  m->state = (m->active_count && xshut && bus->read && bus->write) ? S_HOLD : S_ERROR;
  for (uint8_t i = 0U; i < TOF_MAX_SENSORS; ++i) {
    m->sensor[i].address7 = (uint8_t)(0x30U + i);
    m->sensor[i].status = i < m->active_count ? TOF_STARTING : TOF_DISABLED;
    if (xshut) xshut(xshut_context, i, 0U);
  }
}

void TofVl53Manager_Poll(TofVl53Manager *m, uint32_t now) {
  if (m->state == S_ERROR) return;
  uint8_t i = m->setup_index;
  TofReading *r = &m->sensor[i < TOF_MAX_SENSORS ? i : 0U];
  int rc;
  uint8_t value;

  switch (m->state) {
  case S_HOLD:
    if (!elapsed(now, m->state_ms, 10U)) return;
    m->xshut(m->xshut_context, i, 1U);
    m->boot_read_ok = 0U;
    m->state_ms = now;
    m->state = S_RELEASE_WAIT;
    return;
  case S_RELEASE_WAIT:
    if (!elapsed(now, m->state_ms, 5U)) return;
    m->state = S_BOOT;
    return;
  case S_BOOT:
    value = 0U;
    rc = Vl53_Booted(&m->bus, VL53_DEFAULT_ADDRESS7, &value);
    if (rc == 0) m->boot_read_ok = 1U;
    if (rc == 0 && value) { m->state = S_ID; return; }
    if (elapsed(now, m->state_ms, 120U))
      setup_failed(m, m->boot_read_ok ? TOF_NO_DATA : TOF_I2C_ERROR);
    return;
  case S_ID:
    rc = Vl53_ModelId(&m->bus, VL53_DEFAULT_ADDRESS7, &r->model_id);
    if (rc != 0) { setup_failed(m, TOF_I2C_ERROR); return; }
    if ((r->model_id >> 8) != 0xEAU) { setup_failed(m, TOF_BAD_ID); return; }
    m->state = S_ADDRESS;
    return;
  case S_ADDRESS:
    if (Vl53_SetAddress(&m->bus, VL53_DEFAULT_ADDRESS7, r->address7) != 0) {
      setup_failed(m, TOF_I2C_ERROR); return;
    }
    m->init_step = 0U;
    m->state = S_INIT;
    return;
  case S_INIT:
    if (Vl53_InitStep(&m->bus, r->address7, m->init_step) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    if (++m->init_step == VL53_INIT_REGISTER_COUNT) m->state = S_CAL_START;
    return;
  case S_CAL_START:
    if (Vl53_Start(&m->bus, r->address7) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    m->state_ms = now;
    m->phase_ms = now;
    m->state = S_CAL_READY;
    return;
  case S_CAL_READY:
    if (!elapsed(now, m->state_ms, 5U)) return;
    if (elapsed(now, m->phase_ms, TOF_SAMPLE_TIMEOUT_MS)) {
      setup_failed(m, TOF_NO_DATA); return;
    }
    rc = Vl53_DataReady(&m->bus, r->address7, &value);
    if (rc != 0) { setup_failed(m, TOF_I2C_ERROR); return; }
    if (value) m->state = S_CAL_CLEAR;
    else m->state_ms = now; /* Poll later; no HAL_Delay. */
    return;
  case S_CAL_CLEAR:
    if (Vl53_ClearInterrupt(&m->bus, r->address7) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    m->state = S_CAL_STOP;
    return;
  case S_CAL_STOP:
    if (Vl53_Stop(&m->bus, r->address7) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    m->state = S_CAL_FINISH0;
    return;
  case S_CAL_FINISH0:
    if (Vl53_FinishCalibrationStep(&m->bus, r->address7, 0U) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    m->state = S_CAL_FINISH1;
    return;
  case S_CAL_FINISH1:
    if (Vl53_FinishCalibrationStep(&m->bus, r->address7, 1U) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    m->state = S_START;
    return;
  case S_START:
    if (Vl53_Start(&m->bus, r->address7) != 0) {
      setup_failed(m, TOF_INIT_ERROR); return;
    }
    r->status = TOF_NO_DATA;
    m->run_start_ms[i] = now;
    m->next_check_ms[i] = now + 10U;
    if (++m->setup_index < m->active_count) {
      m->state_ms = now;
      m->state = S_HOLD;
    } else {
      m->state = S_RUN;
    }
    return;
  default:
    break;
  }

  /* Round-robin, one I2C transaction per Poll invocation. */
  for (uint8_t n = 0U; n < m->active_count; ++n) {
    i = (uint8_t)((m->next_sensor + n) % m->active_count);
    if ((int32_t)(now - m->next_check_ms[i]) < 0) continue;
    m->next_sensor = (uint8_t)((i + 1U) % m->active_count);
    r = &m->sensor[i];
    switch (m->phase[i]) {
    case P_READY:
      if (Vl53_DataReady(&m->bus, r->address7, &value) != 0) {
        io_failed(m, i, now); return;
      }
      if (value) m->phase[i] = P_STATUS;
      else m->next_check_ms[i] = now + 10U;
      return;
    case P_STATUS:
      if (Vl53_RangeStatus(&m->bus, r->address7, &value) != 0) {
        io_failed(m, i, now); return;
      }
      r->range_status_raw = value;
      if (value != 9U) {
        r->status = TOF_RANGE_BAD;
        m->phase[i] = P_CLEAR;
      } else m->phase[i] = P_DISTANCE;
      return;
    case P_DISTANCE:
    {
      uint16_t distance = 0U;
      if (Vl53_DistanceMm(&m->bus, r->address7, &distance) != 0) {
        io_failed(m, i, now); return;
      }
      r->raw_mm = distance;
      if (distance == 0U || distance > 4000U) r->status = TOF_RANGE_BAD;
      else {
        m->history[i][2] = m->history[i][1];
        m->history[i][1] = m->history[i][0];
        m->history[i][0] = distance;
        if (r->valid_samples < 3U) ++r->valid_samples;
        r->filtered_mm = filtered(m->history[i], r->valid_samples);
        r->last_valid_ms = now;
        r->status = TOF_OK;
      }
      m->phase[i] = P_CLEAR;
      return;
    }
    case P_CLEAR:
      if (Vl53_ClearInterrupt(&m->bus, r->address7) != 0) {
        io_failed(m, i, now); return;
      }
      m->phase[i] = P_READY;
      m->next_check_ms[i] = now + 10U;
      return;
    default:
      io_failed(m, i, now);
      return;
    }
  }
}

void TofVl53Manager_Snapshot(const TofVl53Manager *m, uint32_t now,
                         TofSnapshot *snapshot) {
  memset(snapshot, 0, sizeof(*snapshot));
  snapshot->active_count = m->active_count;
  snapshot->stop = 1U;
  if (m->state != S_RUN) {
    memcpy(snapshot->sensor, m->sensor, sizeof(snapshot->sensor));
    return;
  }
  snapshot->stop = 0U;
  for (uint8_t i = 0U; i < TOF_MAX_SENSORS; ++i) {
    snapshot->sensor[i] = m->sensor[i];
    if (i >= m->active_count) continue;
    TofReading *r = &snapshot->sensor[i];
    if (r->valid_samples && r->status == TOF_OK &&
        elapsed(now, r->last_valid_ms, TOF_STALE_MS))
      r->status = TOF_STALE;
    else if (!r->valid_samples && r->status == TOF_NO_DATA &&
             elapsed(now, m->run_start_ms[i], TOF_SAMPLE_TIMEOUT_MS))
      r->status = TOF_STALE;
    if (r->status != TOF_OK || r->raw_mm <= TOF_STOP_MM ||
        r->filtered_mm <= TOF_STOP_MM) snapshot->stop = 1U;
  }
}

const char *TofVl53Manager_StatusName(TofStatus status) {
  switch (status) {
  case TOF_DISABLED: return "DISABLED";
  case TOF_STARTING: return "STARTING";
  case TOF_OK: return "OK";
  case TOF_RANGE_BAD: return "RANGE_BAD";
  case TOF_NO_DATA: return "NO_DATA";
  case TOF_STALE: return "STALE";
  case TOF_I2C_ERROR: return "I2C_ERROR";
  case TOF_BAD_ID: return "BAD_ID";
  default: return "INIT_ERROR";
  }
}

const char *TofVl53Manager_StageName(const TofVl53Manager *m) {
  uint8_t state = m->state == S_ERROR ? m->failure_state : m->state;
  switch (state) {
  case S_HOLD: return "HOLD";
  case S_RELEASE_WAIT: return "RELEASE_WAIT";
  case S_BOOT: return "BOOT";
  case S_ID: return "READ_ID";
  case S_ADDRESS: return "SET_ADDRESS";
  case S_INIT: return "INIT_REGS";
  case S_CAL_START: case S_CAL_READY: case S_CAL_CLEAR:
  case S_CAL_STOP: case S_CAL_FINISH0: case S_CAL_FINISH1:
    return "CALIBRATE";
  case S_START: return "START_RANGING";
  case S_RUN: return "RANGING";
  default: return "INVALID";
  }
}

