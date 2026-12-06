#include "sched.h"

#define MAX_TASKS 8

static int tasks[MAX_TASKS];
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

int sched_current(void) {
    return cur < 0 ? -1 : tasks[cur];
}

int sched_add(int task_id) {
    if (count == MAX_TASKS)
        return -1;
    tasks[count++] = task_id;
    return 0;
}

int sched_next(void) {
    if (count == 0)
        return -1;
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