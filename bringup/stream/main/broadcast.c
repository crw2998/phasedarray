#include "broadcast.h"
#include <string.h>

void broadcast_init(broadcast_t *queue, void *memory)
{
    memset(queue, 0, sizeof *queue);
    queue->memory = memory;
    for (unsigned sink = 0; sink < STREAM_SINKS; ++sink) queue->enabled[sink] = true;
}

void *broadcast_reserve(broadcast_t *queue)
{
    bool any = false;
    for (unsigned sink = 0; sink < STREAM_SINKS; ++sink) {
        if (!queue->enabled[sink]) continue;
        any = true;
        if (queue->produced - queue->consumed[sink] >= STREAM_BLOCK_COUNT) return NULL;
    }
    return any ? queue->memory + (queue->produced % STREAM_BLOCK_COUNT) * STREAM_BLOCK_BYTES : NULL;
}

bool broadcast_publish(broadcast_t *queue, size_t length)
{
    if (!length || length > STREAM_BLOCK_BYTES || length % 16 || !broadcast_reserve(queue)) return false;
    queue->lengths[queue->produced % STREAM_BLOCK_COUNT] = length;
    ++queue->produced;
    for (unsigned sink = 0; sink < STREAM_SINKS; ++sink) {
        if (queue->enabled[sink]) {
            uint32_t pending = queue->produced - queue->consumed[sink];
            if (pending > queue->high_water[sink]) queue->high_water[sink] = pending;
        }
    }
    return true;
}

const void *broadcast_peek(broadcast_t *queue, unsigned sink, size_t *length)
{
    if (sink >= STREAM_SINKS || !queue->enabled[sink] || queue->consumed[sink] == queue->produced) return NULL;
    unsigned block = queue->consumed[sink] % STREAM_BLOCK_COUNT;
    *length = queue->lengths[block];
    return queue->memory + block * STREAM_BLOCK_BYTES;
}

void broadcast_release(broadcast_t *queue, unsigned sink)
{
    if (sink < STREAM_SINKS && queue->enabled[sink] && queue->consumed[sink] != queue->produced)
        ++queue->consumed[sink];
}

void broadcast_detach(broadcast_t *queue, unsigned sink)
{
    if (sink < STREAM_SINKS) queue->enabled[sink] = false;
}
