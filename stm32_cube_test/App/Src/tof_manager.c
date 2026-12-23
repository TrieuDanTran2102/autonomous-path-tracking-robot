#include "tof_manager.h"
#include "tof_vl53_manager.h"
#include "main.h"

/* PB8/PB9 I2C1; PD0 left XSHUT, PD1 right XSHUT. */
extern I2C_HandleTypeDef hi2c1;
static TofVl53Manager manager;
static Vl53Bus bus;
static uint8_t initialized;

static int read_reg(void *context, uint8_t address7, uint16_t reg,
                    uint8_t *data, size_t length)
{
    if (length == 0U || length > UINT16_MAX || data == NULL) return -1;
    return HAL_I2C_Mem_Read((I2C_HandleTypeDef *)context, (uint16_t)address7 << 1,
                            reg, I2C_MEMADD_SIZE_16BIT, data, (uint16_t)length,
                            3U) == HAL_OK ? 0 : -1;
}

static int write_reg(void *context, uint8_t address7, uint16_t reg,
                     const uint8_t *data, size_t length)
{
    if (length == 0U || length > UINT16_MAX || data == NULL) return -1;
    return HAL_I2C_Mem_Write((I2C_HandleTypeDef *)context, (uint16_t)address7 << 1,
                             reg, I2C_MEMADD_SIZE_16BIT, (uint8_t *)data,
                             (uint16_t)length, 3U) == HAL_OK ? 0 : -1;
}

static void set_xshut(void *context, uint8_t index, uint8_t enabled)
{
    (void)context;
    if (index < 2U)
        HAL_GPIO_WritePin(GPIOD, index == 0U ? GPIO_PIN_0 : GPIO_PIN_1,
                          enabled ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void tof_manager_init(void)
{
    bus.context = &hi2c1;
    bus.read = read_reg;
    bus.write = write_reg;
    TofVl53Manager_Init(&manager, &bus, set_xshut, NULL, 2U, HAL_GetTick());
    initialized = 1U;
}

void tof_manager_update(void)
{
    if (initialized) TofVl53Manager_Poll(&manager, HAL_GetTick());
}

static int sensor_index(tof_id_t sensor)
{
    if (sensor == TOF_LEFT) return 0;
    if (sensor == TOF_RIGHT) return 1;
    return -1;
}

tof_reading_status_t tof_manager_get_status(tof_id_t sensor)
{
    TofSnapshot snapshot;
    int index = sensor_index(sensor);
    if (!initialized || index < 0) return TOF_READING_DISABLED;
    TofVl53Manager_Snapshot(&manager, HAL_GetTick(), &snapshot);
    return (tof_reading_status_t)snapshot.sensor[index].status;
}

uint16_t tof_manager_get_distance_mm(tof_id_t sensor)
{
    int index = sensor_index(sensor);
    if (!initialized || index < 0 ||
        tof_manager_get_status(sensor) != TOF_READING_OK) return UINT16_MAX;
    return manager.sensor[index].filtered_mm;
}

int Gtof_manager_is_obstacle_detected(void)
{
    TofSnapshot snapshot;
    if (!initialized) return 1;
    TofVl53Manager_Snapshot(&manager, HAL_GetTick(), &snapshot);
    return snapshot.stop != 0U;
}
