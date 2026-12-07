#ifndef TRAP_H
#define TRAP_H

enum trap_kind_t {
    TRAP_TIMER,
    TRAP_ECALL,
    TRAP_UNKNOWN
};

enum trap_kind_t trap_kind(unsigned long mcause);

#endif