#ifndef MOTOR_TEST_CMSIS_OS2_H
#define MOTOR_TEST_CMSIS_OS2_H
#include <stdint.h>
typedef void *osThreadId_t;
typedef void *osMessageQueueId_t;
typedef int osStatus_t;
typedef int osPriority_t;
typedef struct { const char *name; uint32_t stack_size; osPriority_t priority; } osThreadAttr_t;
#define osOK 0
#define osPriorityNormal 24
int32_t osKernelLock(void);
int32_t osKernelRestoreLock(int32_t lock);
uint32_t osKernelGetTickFreq(void);
uint32_t osKernelGetTickCount(void);
osThreadId_t osThreadNew(void (*fn)(void *), void *arg, const osThreadAttr_t *attr);
osMessageQueueId_t osMessageQueueNew(uint32_t count, uint32_t size, const void *attr);
osStatus_t osMessageQueuePut(osMessageQueueId_t q, const void *msg, uint8_t prio, uint32_t timeout);
osStatus_t osMessageQueueGet(osMessageQueueId_t q, void *msg, uint8_t *prio, uint32_t timeout);
#endif
