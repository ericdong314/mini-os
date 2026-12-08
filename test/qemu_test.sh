#! /bin/sh

expected="hello
bss zeroed
too many tasks
task A
task B
back to task A
syscall"

timeout --foreground 10 qemu-system-riscv64 -machine virt -bios none \
        -kernel kernel.elf -nographic -smp 1 > out.txt

fail=0
echo "$expected" | while read -r line; do
    grep -q "$line" out.txt || { echo "MISSING: $line"; exit 1; }
done || fail=1

if [ $fail -eq 0 ]; then echo PASS; else echo "--- output ---"; cat out.txt; exit 1; fi
