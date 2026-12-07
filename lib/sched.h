#ifndef SCHED_H
#define SCHED_H

struct task {
    int id;
    unsigned long *sp;
};


void sched_init(void);
int sched_add(struct task *t);
struct task *sched_current(void);
struct task *sched_next(void);
void sched_set_slice(int ticks);
int sched_tick(void);

#endif