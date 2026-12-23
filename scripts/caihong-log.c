/* Early printf capture for caihong USB logs; no allocation or console calls. */
#include <stdint.h>
#ifndef CAIHONG_LOG_HOST_TEST
#include <machine/machine_routines.h>
#else
static int ml_set_interrupts_enabled(int enabled) { return enabled; }
#endif

#define CAIHONG_LOG_SIZE 65536u
static char log_ring[CAIHONG_LOG_SIZE];
static uint64_t log_total;
static unsigned log_busy;

void caihong_log_putc(unsigned int c);
uint32_t sweet_log_copy(uint64_t *pos, char *out, uint32_t max);
uint64_t sweet_log_position(void);

/* Try once: an NMI/reentrant printf must never wait on its own writer.
 * Contended bytes are dropped; readers and writers never observe partial data.
 */
static int log_enter(void)
{
    unsigned expected = 0;
    return __atomic_compare_exchange_n(&log_busy, &expected, 1, 0,
        __ATOMIC_ACQUIRE, __ATOMIC_RELAXED);
}

static void log_leave(void)
{
    __atomic_store_n(&log_busy, 0, __ATOMIC_RELEASE);
}

void caihong_log_putc(unsigned int c)
{
    int interrupts = ml_set_interrupts_enabled(0);
    if (log_enter()) {
        uint64_t total = __atomic_load_n(&log_total, __ATOMIC_RELAXED);
        log_ring[total % CAIHONG_LOG_SIZE] = (char)c;
        __atomic_store_n(&log_total, total + 1, __ATOMIC_RELEASE);
        log_leave();
    }
    ml_set_interrupts_enabled(interrupts);
}

uint64_t sweet_log_position(void)
{
    return __atomic_load_n(&log_total, __ATOMIC_ACQUIRE);
}

uint32_t sweet_log_copy(uint64_t *pos, char *out, uint32_t max)
{
    uint32_t n = 0;
    int interrupts = ml_set_interrupts_enabled(0);
    if (log_enter()) {
        uint64_t total = __atomic_load_n(&log_total, __ATOMIC_RELAXED);
        if (*pos > total) {
            *pos = total;
        }
        if (total - *pos > CAIHONG_LOG_SIZE) {
            *pos = total - CAIHONG_LOG_SIZE;
        }
        uint64_t available = total - *pos;
        n = available < max ? (uint32_t)available : max;
        /* Bound the interrupt-disabled copy, independently of the caller. */
        if (n > 1400) {
            n = 1400;
        }
        for (uint32_t i = 0; i < n; i++) {
            out[i] = log_ring[(*pos + i) % CAIHONG_LOG_SIZE];
        }
        *pos += n;
        log_leave();
    }
    ml_set_interrupts_enabled(interrupts);
    return n;
}
