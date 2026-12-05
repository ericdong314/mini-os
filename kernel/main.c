#include "../lib/sched.h"

#define UART0 0x10000000UL
#define FINISHER 0x100000UL
#define CLINT_MTIMECMP 0x2004000UL
#define CLINT_MTIME 0x200BFF8UL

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

static volatile int switches;

void trap_handler(void) {
    unsigned long now = *(volatile unsigned long *)CLINT_MTIME;
    *(volatile unsigned long *)CLINT_MTIMECMP = now + 100000;
    uart_puts("tick\n");
    if (sched_tick()) {
        int id = sched_next();
        uart_puts("switch to ");
        uart_putc('0' + id);
        uart_putc('\n');
        switches++;
    }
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
    sched_init();
    sched_add(1);
    sched_add(2);
    sched_set_slice(2);
    timer_init();
    while (switches < 2) ;
    qemu_exit();
    for (;;) ;
}