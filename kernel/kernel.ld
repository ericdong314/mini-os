OUTPUT_ARCH(riscv)
ENTRY(_entry)

SECTIONS {
    . = 0x80000000;

    .text   : { *(.text.entry) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .data   : { *(.data .data.*) }
    . = ALIGN(4096);
    _end = .;
    .bss    : { *(.bss .bss.*) *(COMMON) }
}