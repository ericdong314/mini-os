#include "../lib/sched.h"

#define UART0 0x10000000UL
#define FINISHER 0x100000UL
#define CLINT_MTIMECMP 0x2004000UL
#define CLINT_MTIME 0x200BFF8UL

#define STACK_SIZE 4096
#define FRAME_SIZE 256

extern void trap_vector(void);


static void qemu_exit(void) {
    *(volatile unsigned int *)FINISHER = 0x5555;
}

static void uart_putc(char c) {
    *(volatile char *)UART0 = c;
}

static void uart_puts(const char *s) {
    while (*s)
        uart_putc(*s++);
}


static char stacks[2][STACK_SIZE] __attribute__((aligned(16)));
static unsigned long *task_sp[2];

static void task_create(int id, void (*entry)(void)) {
    unsigned long *frame = (unsigned long *)(stacks[id] + STACK_SIZE - FRAME_SIZE);
    for (int i = 0; i < 32; i++)
        frame[i] = 0;
    frame[0] = (unsigned long)entry;
    task_sp[id] = frame;
}

static void task_a(void) {
    uart_puts("task A\n");
    for (;;) ;
}

static void task_b(void) {
    uart_puts("task B\n");
    qemu_exit();
    for (;;) ;
}


unsigned long *trap_handler(unsigned long *frame) {
    unsigned long now = *(volatile unsigned long *)CLINT_MTIME;
    *(volatile unsigned long *)CLINT_MTIMECMP = now + 100000;
    uart_puts("tick\n");
    int switch_now = sched_tick();
    int cur_task = sched_current();
    if (cur_task < 0)
        switch_now = 1;
    else 
        task_sp[cur_task] = frame;
    if (switch_now)
        cur_task = sched_next();
    return task_sp[cur_task];
}

static void timer_init(void) {
    unsigned long now = *(volatile unsigned long *)CLINT_MTIME;
    *(volatile unsigned long *)CLINT_MTIMECMP = now + 100000;
    asm volatile("csrw mtvec, %0" :: "r"(trap_vector));
    asm volatile("csrs mie, %0" :: "r"(1 << 7));
    asm volatile("csrs mstatus, %0" :: "r"(1 << 3));
}

void main(void) {
    uart_puts("hello\n");
    task_create(0, task_a);
    task_create(1, task_b);
    sched_init();
    sched_add(0);
    sched_add(1);
    sched_set_slice(1);
    timer_init();
    for (;;) ;
}