#ifdef TOF_DEMO
#include "tof_board_g0.h"

static I2C_HandleTypeDef tof_i2c;
static const uint16_t xshut_pins[3] = {GPIO_PIN_0, GPIO_PIN_1, GPIO_PIN_2};
static uint32_t last_i2c_error;
static uint8_t last_hal_status;

static int bus_result(HAL_StatusTypeDef status) {
  if (status == HAL_OK) {
    last_hal_status = 0U;
    last_i2c_error = 0U;
    return 0;
  }
  last_hal_status = (uint8_t)status;
  last_i2c_error = HAL_I2C_GetError(&tof_i2c);
  return -1;
}

void HAL_I2C_MspInit(I2C_HandleTypeDef *hi2c) {
  if (hi2c->Instance != I2C1) return;
  __HAL_RCC_GPIOB_CLK_ENABLE();
  __HAL_RCC_I2C1_CLK_ENABLE();
  GPIO_InitTypeDef pins = {0};
  pins.Pin = GPIO_PIN_8 | GPIO_PIN_9;
  pins.Mode = GPIO_MODE_AF_OD;
  pins.Pull = GPIO_NOPULL; /* External pull-ups required. */
  pins.Speed = GPIO_SPEED_FREQ_HIGH;
  pins.Alternate = GPIO_AF6_I2C1;
  HAL_GPIO_Init(GPIOB, &pins);
}

static int bus_read(void *context, uint8_t address7, uint16_t reg,
                    uint8_t *data, size_t length) {
  I2C_HandleTypeDef *i2c = (I2C_HandleTypeDef *)context;
  if (length == 0U || length > UINT16_MAX) return -1;
  /* Bounded HAL transaction, no delay or data-ready wait. */
  return bus_result(HAL_I2C_Mem_Read(i2c, (uint16_t)address7 << 1, reg,
                                    I2C_MEMADD_SIZE_16BIT, data,
                                    (uint16_t)length, 3U));
}

static int bus_write(void *context, uint8_t address7, uint16_t reg,
                     const uint8_t *data, size_t length) {
  I2C_HandleTypeDef *i2c = (I2C_HandleTypeDef *)context;
  if (length == 0U || length > UINT16_MAX) return -1;
  return bus_result(HAL_I2C_Mem_Write(i2c, (uint16_t)address7 << 1, reg,
                                     I2C_MEMADD_SIZE_16BIT, (uint8_t *)data,
                                     (uint16_t)length, 3U));
}

int TofBoard_Init(void) {
  last_i2c_error = 0U;
  last_hal_status = 0U;
  __HAL_RCC_GPIOC_CLK_ENABLE();
  HAL_GPIO_WritePin(GPIOC, GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_2,
                    GPIO_PIN_RESET);
  GPIO_InitTypeDef pins = {0};
  pins.Pin = GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_2;
  pins.Mode = GPIO_MODE_OUTPUT_OD; /* High releases the line to module pull-up. */
  pins.Pull = GPIO_NOPULL;
  pins.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOC, &pins);

  tof_i2c.Instance = I2C1;
  tof_i2c.Init.Timing = 0x00303D5BU; /* Existing repo's 16 MHz / ~100 kHz example. */
  tof_i2c.Init.OwnAddress1 = 0U;
  tof_i2c.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  tof_i2c.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  tof_i2c.Init.OwnAddress2 = 0U;
  tof_i2c.Init.OwnAddress2Masks = I2C_OA2_NOMASK;
  tof_i2c.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  tof_i2c.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  return bus_result(HAL_I2C_Init(&tof_i2c)) == 0;
}

Vl53Bus TofBoard_Bus(void) {
  Vl53Bus bus = {&tof_i2c, bus_read, bus_write};
  return bus;
}

void TofBoard_Xshut(void *context, uint8_t index, uint8_t enabled) {
  (void)context;
  if (index >= 3U) return;
  HAL_GPIO_WritePin(GPIOC, xshut_pins[index],
                    enabled ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

uint32_t TofBoard_LastI2cError(void) { return last_i2c_error; }
uint8_t TofBoard_LastHalStatus(void) { return last_hal_status; }
#endif
