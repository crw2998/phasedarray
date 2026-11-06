#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define STREAM_BLOCK_BYTES 16384U
#define STREAM_BLOCK_COUNT 256U
#define STREAM_SINKS 2U
#define STREAM_SD 0U
#define STREAM_NET 1U

/* One producer, two independent consumers. Call state operations while holding
 * the caller's mutex. Copy outside that mutex; publish/release only afterward.
 * A consumer's slot cannot be reused until that consumer releases it. */
typedef struct {
    uint8_t *memory;
    uint32_t produced, consumed[STREAM_SINKS], high_water[STREAM_SINKS];
    size_t lengths[STREAM_BLOCK_COUNT];
    bool enabled[STREAM_SINKS];
} broadcast_t;

void broadcast_init(broadcast_t *queue, void *memory);
void *broadcast_reserve(broadcast_t *queue);
bool broadcast_publish(broadcast_t *queue, size_t length);
const void *broadcast_peek(broadcast_t *queue, unsigned sink, size_t *length);
void broadcast_release(broadcast_t *queue, unsigned sink);
void broadcast_detach(broadcast_t *queue, unsigned sink);
