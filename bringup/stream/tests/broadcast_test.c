#include "broadcast.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sched.h>

static broadcast_t queue;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
#define TEST_BLOCKS 2400U

static void *consumer(void *argument)
{
    unsigned sink = *(unsigned *)argument;
    unsigned char scratch[STREAM_BLOCK_BYTES];
    for (unsigned sequence = 0; sequence < TEST_BLOCKS;) {
        size_t length = 0;
        pthread_mutex_lock(&lock);
        const unsigned char *p = broadcast_peek(&queue, sink, &length);
        pthread_mutex_unlock(&lock);
        if (!p) {sched_yield(); continue;}
        memcpy(scratch, p, length);
        /* Copy happens outside the mutex, as on the ESP32. */
        for (size_t i = 0; i < length; ++i) assert(scratch[i] == (unsigned char)(sequence + i));
        assert(length == (sequence == TEST_BLOCKS - 1 ? 32 : STREAM_BLOCK_BYTES));
        pthread_mutex_lock(&lock);
        broadcast_release(&queue, sink);
        pthread_mutex_unlock(&lock);
        ++sequence;
        if (sink == 1 && sequence % 7 == 0) sched_yield();
    }
    return NULL;
}

int main(void)
{
    void *memory = malloc(STREAM_BLOCK_COUNT * STREAM_BLOCK_BYTES);
    assert(memory);
    broadcast_init(&queue, memory);
    assert(!broadcast_publish(&queue, 0));
    assert(!broadcast_publish(&queue, 17));
    for (unsigned i = 0; i < STREAM_BLOCK_COUNT; ++i) {
        assert(broadcast_reserve(&queue));
        assert(broadcast_publish(&queue, STREAM_BLOCK_BYTES));
    }
    assert(!broadcast_reserve(&queue));
    broadcast_release(&queue, 0);
    assert(!broadcast_reserve(&queue)); /* Other consumer still owns that slot. */
    broadcast_release(&queue, 1);
    assert(broadcast_reserve(&queue));
    assert(broadcast_publish(&queue, 16));
    broadcast_detach(&queue, 1);
    broadcast_release(&queue, 0);
    assert(broadcast_reserve(&queue)); /* Failed network cannot block SD. */
    broadcast_detach(&queue, 0);
    assert(!broadcast_reserve(&queue));

    broadcast_init(&queue, memory);
    pthread_t workers[2];
    unsigned sinks[2] = {0, 1};
    assert(pthread_create(&workers[0], NULL, consumer, &sinks[0]) == 0);
    assert(pthread_create(&workers[1], NULL, consumer, &sinks[1]) == 0);
    for (unsigned sequence = 0; sequence < TEST_BLOCKS;) {
        pthread_mutex_lock(&lock);
        unsigned char *p = broadcast_reserve(&queue);
        pthread_mutex_unlock(&lock);
        if (!p) {sched_yield(); continue;}
        size_t length = sequence == TEST_BLOCKS - 1 ? 32 : STREAM_BLOCK_BYTES;
        for (size_t i = 0; i < length; ++i) p[i] = (unsigned char)(sequence + i);
        pthread_mutex_lock(&lock);
        assert(broadcast_publish(&queue, length));
        pthread_mutex_unlock(&lock);
        ++sequence;
    }
    assert(pthread_join(workers[0], NULL) == 0);
    assert(pthread_join(workers[1], NULL) == 0);
    assert(queue.produced == TEST_BLOCKS);
    assert(queue.consumed[0] == TEST_BLOCKS && queue.consumed[1] == TEST_BLOCKS);
    assert(queue.high_water[0] <= STREAM_BLOCK_COUNT && queue.high_water[1] <= STREAM_BLOCK_COUNT);
    free(memory);
    puts("PASS: broadcast queue full/backpressure/detach, wraparound, independent concurrent consumers, no data overwrite");
}
