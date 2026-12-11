#ifndef VM_H
#define VM_H

#define PTE_V (1UL << 0)
#define PTE_R (1UL << 1)
#define PTE_W (1UL << 2)
#define PTE_X (1UL << 3)
#define PTE_U (1UL << 4)

unsigned long vm_index(unsigned long va, int level);
unsigned long pte_make(unsigned long pa, unsigned long flags);
unsigned long pte_pa(unsigned long pte);

unsigned long *vm_create(void);
int vm_map(unsigned long *root, unsigned long va, unsigned long pa, unsigned long flags);
unsigned long vm_lookup(unsigned long *root, unsigned long va);

#endif
