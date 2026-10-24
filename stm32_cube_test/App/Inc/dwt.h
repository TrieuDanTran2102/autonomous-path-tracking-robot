#ifndef DWT_H
#define DWT_H

#include <stdint.h>
#include "stm32f4xx.h"

void DWT_Init(void);
uint32_t DWT_GetCycles(void);
uint32_t DWT_CyclesToUs(uint32_t cycles);
#endif