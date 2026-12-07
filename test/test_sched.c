#include <assert.h>
#include <stddef.h>
#include "../lib/sched.h"

int main(void) {
    struct task a = { .id = 1 }, b = { .id = 2 }, c = { .id = 3 };

    sched_init();
    sched_add(&a);
    sched_add(&b);
    sched_add(&c);

    assert(sched_next() == &a);
    assert(sched_next() == &b);
    assert(sched_next() == &c);
    assert(sched_next() == &a);   /* wraps around */

    /* empty scheduler */
    sched_init();
    assert(sched_next() == NULL);

    /* full scheduler */
    struct task many[10];
    sched_init();
    for (int i = 0; i < 9; i++) {
        sched_add(&many[i]);
    }
    assert(sched_add(&many[9]) == -1);

    /* time slice: switch every 3 ticks */
    sched_init();
    sched_add(&a);
    sched_add(&b);
    sched_set_slice(3);
    assert(sched_tick() == 0);   /* tick 1: keep running */
    assert(sched_tick() == 0);   /* tick 2: keep running */
    assert(sched_tick() == 1);   /* tick 3: time to switch */
    assert(sched_tick() == 0);   /* counter restarted */
    
    /* accessor */
    sched_init();
    sched_add(&a);
    sched_add(&b);
    assert(sched_current() == NULL);
    sched_next();
    assert(sched_current() == &a);
    sched_next();
    assert(sched_current() == &b);
    
    return 0;
}