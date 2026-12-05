#define UART0 0x10000000UL
#define FINISHER 0x100000UL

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

void main(void) {
    uart_puts("hello\n");
    qemu_exit();
    for (;;) ;
}