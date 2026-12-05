#define UART0 0x10000000UL
#define FINISHER 0x100000UL
#define CLINT_MTIMECMP 0x2004000UL
#define CLINT_MTIME 0x200BFF8UL

static volatile int ticked;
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


void trap_handler(void) {
    *(volatile unsigned long *)CLINT_MTIMECMP = ~0UL;
    uart_puts("tick\n");
    ticked = 1;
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
    timer_init();
    while (!ticked) ;
    qemu_exit();
    for (;;) ;
}