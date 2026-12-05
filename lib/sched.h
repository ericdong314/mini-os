#ifndef SCHED_H
#define SCHED_H

void sched_init(void);
int sched_add(int task_id);
int sched_next(void);

#endif