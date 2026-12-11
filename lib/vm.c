#include <stddef.h>
#include "vm.h"
#include "pmm.h"

#define PAGE_SHIFT 12
#define PPN_SHIFT 10
#define PPN_MASK 0xFFFFFFFFFFFUL

#define PTES_PER_PAGE 512

unsigned long vm_index(unsigned long va, int level) {
    return (va >> (PAGE_SHIFT + 9 * level)) & 0x1FF;
}

unsigned long pte_make(unsigned long pa, unsigned long flags) {
    return ((pa >> PAGE_SHIFT) << PPN_SHIFT) | flags;
}

unsigned long pte_pa(unsigned long pte) {
    return ((pte >> PPN_SHIFT) & PPN_MASK) << PAGE_SHIFT;
}

unsigned long *vm_create(void) {
    unsigned long *table = pmm_alloc();
    if (!table)
        return NULL;
    for (int i = 0; i < PTES_PER_PAGE; i++)
        table[i] = 0;
    return table;
}

unsigned long vm_lookup(unsigned long *root, unsigned long va) {
    unsigned long *table = root;

    for (int level = 2; level > 0; level--) {
        unsigned long pte = table[vm_index(va, level)];
        if (!(pte & PTE_V))
            return 0;
        table = (unsigned long *)pte_pa(pte);
    }

    unsigned long pte = table[vm_index(va, 0)];
    if (!(pte & PTE_V))
        return 0;
    return pte_pa(pte) | (va & 0xFFF);
}

int vm_map(unsigned long *root, unsigned long va, unsigned long pa, unsigned long flags) {
    unsigned long *table = root;

    for (int level = 2; level > 0; level--) {
        unsigned long *pte = &table[vm_index(va, level)];
        if (!(*pte & PTE_V)) {
            unsigned long *next = vm_create();
            if (!next)
                return -1;
            *pte = pte_make((unsigned long)next, PTE_V);
        }
        table = (unsigned long *)pte_pa(*pte);
    }

    table[vm_index(va, 0)] = pte_make(pa, flags | PTE_V);
    return 0;
}
