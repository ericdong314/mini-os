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
    
    return 0;
}