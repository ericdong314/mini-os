#include "sched.h"

#define MAX_TASKS 8

static int tasks[MAX_TASKS];
static int count;
static int cur;

void sched_init(void) {
    count = 0;
    cur = -1;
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