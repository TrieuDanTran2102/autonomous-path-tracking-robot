#ifndef TOF_BENCH_APP_H
#define TOF_BENCH_APP_H

#include "main.h"

void TofBench_Init(UART_HandleTypeDef *uart);
void TofBench_Poll(uint32_t now_ms);
void TofBench_TxComplete(UART_HandleTypeDef *uart);

#endif
