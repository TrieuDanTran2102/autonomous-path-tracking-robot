/*
 * Bench subset adapted from STMicroelectronics' VL53L1X ULD register flow and
 * configuration table in https://github.com/stm32duino/VL53L1X .
 * This is not the unmodified STSW-IMG009 package. See docs/VL53L1X_BENCH.md.
 *
 * Copyright (c) 2018 STMicroelectronics. All rights reserved.
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 * 1. Redistributions of source code must retain the above copyright notice,
 *    this list of conditions and the following disclaimer.
 * 2. Redistributions in binary form must reproduce the above copyright notice,
 *    this list of conditions and the following disclaimer in the documentation
 *    and/or other materials provided with the distribution.
 * 3. Neither the name of STMicroelectronics nor the names of its contributors
 *    may be used to endorse or promote products derived from this software
 *    without specific prior written permission.
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
 * ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
 * LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */
#include "vl53l1x_bench.h"

/* ST default configuration, indexed 0x002D..0x0087. 0x2E/0x2F select AVDD
 * pull-up mode for the sample 3.3 V breakout wiring; verify module schematic. */
static const uint8_t init_config[VL53_INIT_REGISTER_COUNT] = {
  0x00,0x01,0x01,0x01,0x02,0x00,0x02,0x08,0x00,0x08,0x10,0x01,
  0x01,0x00,0x00,0x00,0x00,0xFF,0x00,0x0F,0x00,0x00,0x00,0x00,
  0x00,0x20,0x0B,0x00,0x00,0x02,0x0A,0x21,0x00,0x00,0x05,0x00,
  0x00,0x00,0x00,0xC8,0x00,0x00,0x38,0xFF,0x01,0x00,0x08,0x00,
  0x00,0x01,0xCC,0x0F,0x01,0xF1,0x0D,0x01,0x68,0x00,0x80,0x08,
  0xB8,0x00,0x00,0x00,0x00,0x0F,0x89,0x00,0x00,0x00,0x00,0x00,
  0x00,0x00,0x01,0x0F,0x0D,0x0E,0x0E,0x00,0x00,0x02,0xC7,0xFF,
  0x9B,0x00,0x00,0x00,0x01,0x00,0x00
};

static int read8(const Vl53Bus *bus, uint8_t address7, uint16_t reg,
                 uint8_t *value) {
  return bus->read(bus->context, address7, reg, value, 1U);
}

static int write8(const Vl53Bus *bus, uint8_t address7, uint16_t reg,
                  uint8_t value) {
  return bus->write(bus->context, address7, reg, &value, 1U);
}

int Vl53_Booted(const Vl53Bus *bus, uint8_t address7, uint8_t *booted) {
  uint8_t value = 0U;
  int error = read8(bus, address7, 0x00E5U, &value);
  if (error == 0) *booted = (uint8_t)(value & 1U);
  return error;
}

int Vl53_ModelId(const Vl53Bus *bus, uint8_t address7, uint16_t *model_id) {
  uint8_t value[2] = {0U, 0U};
  int error = bus->read(bus->context, address7, 0x010FU, value, sizeof(value));
  if (error == 0) *model_id = (uint16_t)(((uint16_t)value[0] << 8) | value[1]);
  return error;
}

int Vl53_SetAddress(const Vl53Bus *bus, uint8_t old_address7,
                    uint8_t new_address7) {
  if (new_address7 < 0x08U || new_address7 > 0x77U ||
      new_address7 == VL53_DEFAULT_ADDRESS7) return -1;
  return write8(bus, old_address7, 0x0001U, new_address7);
}

int Vl53_InitStep(const Vl53Bus *bus, uint8_t address7, uint8_t step) {
  if (step >= VL53_INIT_REGISTER_COUNT) return -1;
  return write8(bus, address7, (uint16_t)(0x002DU + step), init_config[step]);
}

int Vl53_Start(const Vl53Bus *bus, uint8_t address7) {
  return write8(bus, address7, 0x0087U, 0x40U);
}

int Vl53_Stop(const Vl53Bus *bus, uint8_t address7) {
  return write8(bus, address7, 0x0087U, 0x00U);
}

int Vl53_DataReady(const Vl53Bus *bus, uint8_t address7, uint8_t *ready) {
  uint8_t value = 0U;
  int error = read8(bus, address7, 0x0031U, &value);
  if (error == 0) *ready = (uint8_t)(value & 1U); /* 0x30=0x01: active high */
  return error;
}

int Vl53_RangeStatus(const Vl53Bus *bus, uint8_t address7, uint8_t *status) {
  uint8_t value = 0U;
  int error = read8(bus, address7, 0x0089U, &value);
  if (error == 0) *status = (uint8_t)(value & 0x1FU);
  return error;
}

int Vl53_DistanceMm(const Vl53Bus *bus, uint8_t address7, uint16_t *distance) {
  uint8_t value[2] = {0U, 0U};
  int error = bus->read(bus->context, address7, 0x0096U, value, sizeof(value));
  if (error == 0) *distance = (uint16_t)(((uint16_t)value[0] << 8) | value[1]);
  return error;
}

int Vl53_ClearInterrupt(const Vl53Bus *bus, uint8_t address7) {
  return write8(bus, address7, 0x0086U, 0x01U);
}

int Vl53_FinishCalibrationStep(const Vl53Bus *bus, uint8_t address7,
                               uint8_t step) {
  if (step == 0U) return write8(bus, address7, 0x0008U, 0x09U);
  if (step == 1U) return write8(bus, address7, 0x000BU, 0x00U);
  return -1;
}
