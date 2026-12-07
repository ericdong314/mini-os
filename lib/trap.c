#include "trap.h"

#define INTERRUPT_BIT (1UL << 63)

enum trap_kind_t trap_kind(unsigned long mcause) {
    int is_interrupt = (mcause & INTERRUPT_BIT) >> 63;
    unsigned long code = (mcause & ~INTERRUPT_BIT);

    if (is_interrupt && code == 7) {
        return TRAP_TIMER;
    } else if (!is_interrupt && code == 11) {
        return TRAP_ECALL;
    }
    return TRAP_UNKNOWN;
}