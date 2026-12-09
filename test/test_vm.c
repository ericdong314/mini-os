#include <assert.h>
#include "../lib/vm.h"

int main(void) {
    unsigned long va = (1UL << 30) | (2UL << 21) | (3UL << 12) | 0x45;
    assert(vm_index(va, 2) == 1);
    assert(vm_index(va, 1) == 2);
    assert(vm_index(va, 0) == 3);

    unsigned long pte = pte_make(0x80004000UL, PTE_V | PTE_R);
    assert(pte_pa(pte) == 0x80004000UL);
    assert(pte & PTE_V);
    assert(pte & PTE_R);
    assert(!(pte & PTE_W));
    return 0;
}