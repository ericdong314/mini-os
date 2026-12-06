#include <assert.h>
#include "../lib/sched.h"

int main(void) {
    sched_init();
    sched_add(10);
    sched_add(20);
    sched_add(30);

    assert(sched_next() == 10);
    assert(sched_next() == 20);
    assert(sched_next() == 30);
    assert(sched_next() == 10);   /* wraps around */

    /* empty scheduler */
    sched_init();
    assert(sched_next() == -1);

    /* full scheduler */
    sched_init();
    for (int i = 0; i < 9; i++) {
        sched_add(i);
    }
    assert(sched_add(9) == -1);

    /* time slice: switch every 3 ticks */
    sched_init();
    sched_add(1);
    sched_add(2);
    sched_set_slice(3);
    assert(sched_tick() == 0);   /* tick 1: keep running */
    assert(sched_tick() == 0);   /* tick 2: keep running */
    assert(sched_tick() == 1);   /* tick 3: time to switch */
    assert(sched_tick() == 0);   /* counter restarted */
    
    /* accessor */
    sched_init();
    sched_add(7);
    sched_add(8);
    assert(sched_current() == -1);
    sched_next();
    assert(sched_current() == 7);
    sched_next();
    assert(sched_current() == 8);
    
    return 0;
}