#ifndef ROBOT_USB_CDC_H
#define ROBOT_USB_CDC_H

#include <stdint.h>

int usb_cdc_init(void);
void usb_cdc_process(void);
int usb_cdc_write(const uint8_t *data, uint16_t length);
int usb_cdc_read_byte(uint8_t *byte);

#endif
