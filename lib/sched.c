#include <stddef.h>
#include "sched.h"

#define MAX_TASKS 8

static struct task *tasks[MAX_TASKS];
static int count;
static int cur;

static int slice;
static int elapsed;

void sched_init(void) {
    count = 0;
    cur = -1;
    slice = 1;
    elapsed = 0;
}

struct task *sched_current(void) {
    return cur < 0 ? NULL : tasks[cur];
}

int sched_add(struct task *t) {
    if (count == MAX_TASKS)
        return -1;
    tasks[count++] = t;
    return 0;
}

struct task *sched_next(void) {
    if (count == 0)
        return NULL;
    cur = (cur + 1) % count;
    return tasks[cur];
}

void sched_set_slice(int ticks) {
    slice = ticks;
}

int sched_tick(void) {
    elapsed++;
    if (elapsed >= slice) {
        elapsed = 0;
        return 1;
    }
    return 0;
}