#include "dwt.h"

void DWT_Init(void) {
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

uint32_t DWT_GetCycles(void) {return DWT->CYCCNT;}

uint32_t DWT_CyclesToUs(uint32_t cycles) {
    return cycles / (SystemCoreClock / 1000000);
}