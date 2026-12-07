#include <assert.h>
#include "../lib/trap.h"

int main(void) {
    assert(trap_kind(0x8000000000000007UL) == TRAP_TIMER);
    assert(trap_kind(11) == TRAP_ECALL);
    assert(trap_kind(2) == TRAP_UNKNOWN);
    assert(trap_kind(0x8000000000000003UL) == TRAP_UNKNOWN);
    return 0;
}