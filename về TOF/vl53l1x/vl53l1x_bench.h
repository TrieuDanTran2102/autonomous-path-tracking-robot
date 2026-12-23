#ifndef VL53L1X_BENCH_H
#define VL53L1X_BENCH_H

#include <stddef.h>
#include <stdint.h>

/* HAL-independent I2C contract. Addresses here are 7-bit addresses. */
typedef struct {
  void *context;
  int (*read)(void *context, uint8_t address7, uint16_t reg,
              uint8_t *data, size_t length);
  int (*write)(void *context, uint8_t address7, uint16_t reg,
               const uint8_t *data, size_t length);
} Vl53Bus;

#define VL53_DEFAULT_ADDRESS7 0x29U
#define VL53_INIT_REGISTER_COUNT 91U

int Vl53_Booted(const Vl53Bus *bus, uint8_t address7, uint8_t *booted);
int Vl53_ModelId(const Vl53Bus *bus, uint8_t address7, uint16_t *model_id);
int Vl53_SetAddress(const Vl53Bus *bus, uint8_t old_address7,
                    uint8_t new_address7);
int Vl53_InitStep(const Vl53Bus *bus, uint8_t address7, uint8_t step);
int Vl53_Start(const Vl53Bus *bus, uint8_t address7);
int Vl53_Stop(const Vl53Bus *bus, uint8_t address7);
int Vl53_DataReady(const Vl53Bus *bus, uint8_t address7, uint8_t *ready);
int Vl53_RangeStatus(const Vl53Bus *bus, uint8_t address7, uint8_t *status);
int Vl53_DistanceMm(const Vl53Bus *bus, uint8_t address7, uint16_t *distance);
int Vl53_ClearInterrupt(const Vl53Bus *bus, uint8_t address7);
int Vl53_FinishCalibrationStep(const Vl53Bus *bus, uint8_t address7,
                               uint8_t step);

#endif
