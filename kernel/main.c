#define UART0 0x10000000UL

static void uart_putc(char c) {
    *(volatile char *)UART0 = c;
}

static void uart_puts(const char *s) {
    while (*s)
        uart_putc(*s++);
}

void main(void) {
    uart_puts("hello\n");
    for (;;) ;
}