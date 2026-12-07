CC_RV = riscv64-linux-gnu-gcc
RVFLAGS = -Wall -ffreestanding -nostdlib -fno-pie -no-pie -mcmodel=medany -mno-relax -Wl,--build-id=none -T kernel/kernel.ld

.PHONY: all test run qemu-test clean

all: test qemu-test

qemu-test: kernel.elf
	sh test/qemu_test.sh

run: kernel.elf
	qemu-system-riscv64 -machine virt -bios none -kernel kernel.elf -nographic -smp 1

kernel.elf: kernel/entry.S kernel/trap.S kernel/main.c lib/sched.c lib/trap.c lib/pmm.c kernel/kernel.ld
	$(CC_RV) $(RVFLAGS) -o $@ kernel/entry.S kernel/trap.S kernel/main.c lib/sched.c lib/trap.c lib/pmm.c


test: test/test_pmm test/test_sched test/test_trap
	./test/test_pmm
	./test/test_sched
	./test/test_trap

test/test_pmm: test/test_pmm.c lib/pmm.c
	gcc -Wall -o $@ $^

test/test_sched: test/test_sched.c lib/sched.c
	gcc -Wall -o $@ $^

test/test_trap: test/test_trap.c lib/trap.c
	gcc -Wall -o $@ $^

clean:
	rm -f kernel.elf out.txt test/test_pmm test/test_sched