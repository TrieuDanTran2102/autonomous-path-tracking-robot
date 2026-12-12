#include "bootloader.h"

#include "stm32f4xx_hal.h"

#define SYSTEM_MEMORY_BASE 0x1FFF0000UL
#define DFU_MAGIC 0x44465531UL

/* System reset preserves SRAM; the startup code must leave .noinit untouched. */
static volatile uint32_t dfu_request[2] __attribute__((section(".noinit"), used));

void bootloader_request_dfu(void)
{
    dfu_request[0] = DFU_MAGIC;
    dfu_request[1] = ~DFU_MAGIC;
    __DSB();
    NVIC_SystemReset();
    for (;;) { }
}

void bootloader_enter_if_requested(void)
{
    uint32_t stack_pointer;
    uint32_t reset_handler;

    if (dfu_request[0] != DFU_MAGIC || dfu_request[1] != ~DFU_MAGIC) return;
    dfu_request[0] = 0U;
    dfu_request[1] = 0U;

    /* Called immediately after reset, before HAL, USB, SysTick or RTOS init. */
    stack_pointer = *(const uint32_t *)SYSTEM_MEMORY_BASE;
    reset_handler = *(const uint32_t *)(SYSTEM_MEMORY_BASE + 4U);
    if (stack_pointer < 0x20000000UL || stack_pointer > 0x20020000UL ||
        (reset_handler & 1U) == 0U) return;

    __disable_irq();
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    __HAL_SYSCFG_REMAPMEMORY_SYSTEMFLASH();
    SCB->VTOR = SYSTEM_MEMORY_BASE;
    __DSB();
    __ISB();
    __asm volatile ("msr msp, %0\n"
                    "cpsie i\n"
                    "bx %1\n"
                    : : "r" (stack_pointer), "r" (reset_handler) : "memory");
    for (;;) { }
}
