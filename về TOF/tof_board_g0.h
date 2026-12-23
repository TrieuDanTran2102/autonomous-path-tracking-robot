#ifndef TOF_BOARD_G0_H
#define TOF_BOARD_G0_H

#include "main.h"
#include "vl53l1x_bench.h"
#include <stdint.h>

/* Sample wiring only: I2C1 PB8/PB9; XSHUT PC0/PC1/PC2. */
int TofBoard_Init(void);
Vl53Bus TofBoard_Bus(void);
void TofBoard_Xshut(void *context, uint8_t index, uint8_t enabled);
uint32_t TofBoard_LastI2cError(void);
uint8_t TofBoard_LastHalStatus(void);

#endif
