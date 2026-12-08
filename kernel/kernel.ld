OUTPUT_ARCH(riscv)
ENTRY(_entry)

SECTIONS {
    . = 0x80000000;

    .text   : { *(.text.entry) *(.text .text.*) }
    .rodata : { *(.rodata .rodata.*) }
    .data   : { *(.data .data.*) }
    .bss    : { . = ALIGN(8);
                _bss_start = .;
                *(.bss .bss.*) *(COMMON)
                . = ALIGN(8);
                _bss_end = .; }
    . = ALIGN(4096);
    _end = .;
}