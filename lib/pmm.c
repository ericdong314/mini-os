#include <stdint.h>
#include <stddef.h>
#include "pmm.h"

struct node {
    struct node *next;
};

static struct node *free_list;


void pmm_init(void *start, void *end) {
    free_list = NULL;
    uintptr_t p = ((uintptr_t)start + 4095) & ~(uintptr_t)4095;
    for (; p + 4096 <= (uintptr_t)end; p += 4096)
        pmm_free((void *)p);
}

void *pmm_alloc(void) {
    struct node *n = free_list;
    if (n) free_list = n->next;
    return n;
}

void pmm_free(void *page) {
    struct node *n = page;
    n->next = free_list;
    free_list = n;
}
