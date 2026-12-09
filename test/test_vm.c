#include <assert.h>
#include <stddef.h>
#include "../lib/vm.h"
#include "../lib/pmm.h"

#define PAGE 4096
static char arena[PAGE * 16] __attribute__((aligned(PAGE)));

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
    
    pmm_init(arena, arena + sizeof arena);
    unsigned long *root = vm_create();
    assert(root != NULL);

    unsigned long map_va = 0x40000000UL;
    assert(vm_lookup(root, map_va) == 0);

    assert(vm_map(root, map_va, 0x80005000UL, PTE_R | PTE_W) == 0);
    assert(vm_lookup(root, map_va) == 0x80005000UL);
    assert(vm_lookup(root, map_va + 0x123) == 0x80005123UL);
    assert(vm_lookup(root, map_va + 0x1000) == 0);

    /* second mapping, neighbouring page */
    assert(vm_map(root, map_va + 0x1000, 0x80006000UL, PTE_R) == 0);
    assert(vm_lookup(root, map_va + 0x1000) == 0x80006000UL);
    assert(vm_lookup(root, map_va) == 0x80005000UL);   /* first one intact */

    /* remap the first page elsewhere */
    assert(vm_map(root, map_va, 0x80007000UL, PTE_R | PTE_W) == 0);
    assert(vm_lookup(root, map_va) == 0x80007000UL);

    /* far-away address: different level 2 index, needs new tables */
    unsigned long far_va = 0x80000000UL;
    assert(vm_map(root, far_va, far_va, PTE_R | PTE_X) == 0);
    assert(vm_lookup(root, far_va) == far_va);
    assert(vm_lookup(root, map_va) == 0x80007000UL);   /* still intact */
    return 0;
}