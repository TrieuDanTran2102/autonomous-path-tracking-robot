#ifdef TOF_DEMO
#include "tof_bench_app.h"
#include "tof_board_g0.h"
#include "tof_manager.h"
#include <stdio.h>

#ifndef TOF_SENSOR_COUNT
#define TOF_SENSOR_COUNT 1U
#endif

static UART_HandleTypeDef *log_uart;
static TofManager manager;
static char log_buffer[220];
static volatile uint8_t log_busy;
static uint32_t last_log_ms;
static uint8_t board_ready;

void TofBench_Init(UART_HandleTypeDef *uart) {
  log_uart = uart;
  board_ready = (uint8_t)TofBoard_Init();
  Vl53Bus bus = TofBoard_Bus();
  TofManager_Init(&manager, &bus, TofBoard_Xshut, 0,
                  board_ready ? TOF_SENSOR_COUNT : 0U, HAL_GetTick());
  last_log_ms = HAL_GetTick() - 200U;
}

void TofBench_Poll(uint32_t now_ms) {
  if (board_ready) TofManager_Poll(&manager, now_ms);
  if ((uint32_t)(now_ms - last_log_ms) < 200U || log_busy) return;
  last_log_ms = now_ms;
  TofSnapshot snapshot;
  TofManager_Snapshot(&manager, now_ms, &snapshot);
  const char *names[3] = {"L", "C", "R"};
  int used = snprintf(log_buffer, sizeof(log_buffer), "TOF t=%lu",
                      (unsigned long)now_ms);
  if (used < 0 || used >= (int)sizeof(log_buffer)) return;
  for (uint8_t i = 0U; i < snapshot.active_count; ++i) {
    const TofReading *r = &snapshot.sensor[i];
    int n = snprintf(log_buffer + used, sizeof(log_buffer) - (size_t)used,
                     " %s=%u/%u:%s:rs%u:e%lu", names[i],
                     (unsigned)r->raw_mm, (unsigned)r->filtered_mm,
                     TofManager_StatusName(r->status),
                     (unsigned)r->range_status_raw,
                     (unsigned long)r->i2c_errors);
    if (n < 0 || n >= (int)(sizeof(log_buffer) - (size_t)used)) return;
    used += n;
  }
  int n = snprintf(log_buffer + used, sizeof(log_buffer) - (size_t)used,
                   " STOP=%u stage=%s hal=%u i2c=0x%08lX%s\r\n",
                   (unsigned)snapshot.stop,
                   board_ready ? TofManager_StageName(&manager) : "BOARD_INIT",
                   (unsigned)TofBoard_LastHalStatus(),
                   (unsigned long)TofBoard_LastI2cError(),
                   board_ready ? "" : " BOARD_INIT_ERROR");
  if (n < 0 || n >= (int)(sizeof(log_buffer) - (size_t)used)) return;
  used += n;
  log_busy = 1U;
  if (HAL_UART_Transmit_IT(log_uart, (uint8_t *)log_buffer, (uint16_t)used)
      != HAL_OK) log_busy = 0U;
}

void TofBench_TxComplete(UART_HandleTypeDef *uart) {
  if (uart == log_uart) log_busy = 0U;
}
#endif
