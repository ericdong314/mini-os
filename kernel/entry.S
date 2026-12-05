.section .text.entry
.global _entry
_entry:
    la sp, stack_top
    call main
1:  j 1b

.section .bss
.balign 16
stack_bottom:
    .skip 4096
stack_top: