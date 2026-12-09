#include "vm.h"

#define PAGE_SHIFT 12
#define PPN_SHIFT 10
#define PPN_MASK 0xFFFFFFFFFFFUL

unsigned long vm_index(unsigned long va, int level) {
    return (va >> (PAGE_SHIFT + 9 * level)) & 0x1FF;
}

unsigned long pte_make(unsigned long pa, unsigned long flags) {
    return ((pa >> PAGE_SHIFT) << PPN_SHIFT) | flags;
}

unsigned long pte_pa(unsigned long pte) {
    return ((pte >> PPN_SHIFT) & PPN_MASK) << PAGE_SHIFT;
}