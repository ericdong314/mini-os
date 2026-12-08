.section .text.entry
.global _entry
_entry:
#ifdef DIRTY_BSS
    la t0, _bss_start
    la t1, _bss_end
    li t2, -1
1:  bgeu t0, t1, 2f
    sd t2, 0(t0)
    addi t0, t0, 8
    j 1b
2:
#endif

    la t0, _bss_start
    la t1, _bss_end
1:  bgeu t0, t1, 2f
    sd zero, 0(t0)
    addi t0, t0, 8
    j 1b
2:
    la sp, stack_top
    call main
1:  j 1b

.section .bss
.balign 16
stack_bottom:
    .skip 4096
stack_top: