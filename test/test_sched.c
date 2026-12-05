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
    return 0;
}