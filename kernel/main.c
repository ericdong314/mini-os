#include <stddef.h>
#include "../lib/sched.h"
#include "../lib/trap.h"
#include "../lib/pmm.h"
#include "../lib/defs.h"

#define UART0 0x10000000UL
#define FINISHER 0x100000UL
#define CLINT_MTIMECMP 0x2004000UL
#define CLINT_MTIME 0x200BFF8UL
#define STACK_SIZE 4096
#define FRAME_SIZE 256
#define RAM_END 0x88000000UL

extern char _end[];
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


static struct task tasks[MAX_TASKS];
static int next_slot;

static void task_create(int id, void (*entry)(void)) {
    if (next_slot >= MAX_TASKS) {
        uart_puts("too many tasks\n");
        return;
    }
    int slot = next_slot++;
    char *stack = pmm_alloc();
    if (!stack) {
        uart_puts("out of memory\n");
        for (;;) ;
    }
    unsigned long *frame = (unsigned long *)(stack + STACK_SIZE - FRAME_SIZE);
    for (int i = 0; i < 32; i++)
        frame[i] = 0;
    frame[0] = (unsigned long)entry;
    tasks[slot].id = id;
    tasks[slot].sp = frame;
    sched_add(&tasks[slot]);
}

static inline void fill_regs_a(void) {
    asm volatile(
        ".irp reg, t0, t1, t2, t3, t4, t5, t6, "
        "a0, a1, a2, a3, a4, a5, a6, a7, "
        "s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, ra\n"
        "li \\reg, 0xAAAAAAAAAAAAAAAA\n"
        ".endr\n"
        :
        :
        : "t0","t1","t2","t3","t4","t5","t6",
          "a0","a1","a2","a3","a4","a5","a6","a7",
          "s1","s2","s3","s4","s5","s6","s7","s8","s9","s10","s11","ra"
    );
}

static inline void fill_regs_b(void) {
    asm volatile(
        ".irp reg, t0, t1, t2, t3, t4, t5, t6, "
        "a0, a1, a2, a3, a4, a5, a6, a7, "
        "s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, ra\n"
        "li \\reg, 0xBBBBBBBBBBBBBBBB\n"
        ".endr\n"
        :
        :
        : "t0","t1","t2","t3","t4","t5","t6",
          "a0","a1","a2","a3","a4","a5","a6","a7",
          "s1","s2","s3","s4","s5","s6","s7","s8","s9","s10","s11","ra"
    );
}

static void task_a(void) {
    uart_puts("task A\n");
    // asm volatile("ecall");
    // uart_puts("back to task A\n");
    for (;;) {
        fill_regs_a();
    };
}

static void task_b(void) {
    uart_puts("task B\n");
    // qemu_exit();
    for (;;) {
        fill_regs_b();
    }
}

unsigned long *trap_handler(unsigned long *frame) {
    unsigned long cause;
    asm volatile("csrr %0, mcause" : "=r"(cause));

    switch (trap_kind(cause)) {
    case TRAP_ECALL:
        uart_puts("syscall\n");
        frame[0] += 4;
        return frame;

    case TRAP_TIMER: {
        unsigned long now = *(volatile unsigned long *)CLINT_MTIME;
        *(volatile unsigned long *)CLINT_MTIMECMP = now + 100000;
        int switch_now = sched_tick();
        struct task *cur_task = sched_current();
        if (cur_task == NULL)
            switch_now = 1;
        else
            cur_task->sp = frame;
        if (switch_now)
            cur_task = sched_next();
        return cur_task->sp;
    }

    default:
        uart_puts("unknown trap\n");
        for (;;) ;
    }
}

static void timer_init(void) {
    unsigned long now = *(volatile unsigned long *)CLINT_MTIME;
    *(volatile unsigned long *)CLINT_MTIMECMP = now + 100000;
    asm volatile("csrw mtvec, %0" :: "r"(trap_vector));
    asm volatile("csrs mie, %0" :: "r"(1 << 7));
    asm volatile("csrs mstatus, %0" :: "r"(1 << 3));
}

static int canary;

void main(void) {
    uart_puts("hello\n");
    if (canary == 0)
        uart_puts("bss zeroed\n");
    pmm_init(_end, (void *)RAM_END);
    sched_init();
    task_create(1280523264, task_a);
    task_create(1280523265, task_b);
    // task_create(1280523266, task_a);
    // task_create(1280523267, task_b);
    sched_set_slice(1);
    timer_init();
    for (;;) ;
}