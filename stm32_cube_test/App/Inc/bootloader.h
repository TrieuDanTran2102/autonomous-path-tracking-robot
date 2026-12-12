#ifndef ROBOT_BOOTLOADER_H
#define ROBOT_BOOTLOADER_H

/* Keep BOOT0 low; this software request enters the STM32 ROM USB DFU loader. */
void bootloader_enter_if_requested(void);
void bootloader_request_dfu(void) __attribute__((noreturn));

#endif
