#include <assert.h>
#include <stdint.h>
#include "../lib/pmm.h"

#define PAGE 4096

static char arena[PAGE * 4] __attribute__((aligned(PAGE)));

int main(void) {
    pmm_init(arena, arena + sizeof arena);

    void *a = pmm_alloc();
    void *b = pmm_alloc();
    assert(a && b && a != b);
    assert(((uintptr_t)a % PAGE) == 0);

    pmm_free(a);
    assert(pmm_alloc() == a);   /* freed page is reused */
    return 0;
}
