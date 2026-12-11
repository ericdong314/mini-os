CC_RV = riscv64-linux-gnu-gcc
RVFLAGS = -Wall -ffreestanding -nostdlib -fno-pie -no-pie -mcmodel=medany -mno-relax -Wl,--build-id=none -T kernel/kernel.ld -D DIRTY_BSS -g

.PHONY: all test run qemu-test clean

all: test qemu-test

qemu-test: kernel.elf
	sh test/qemu_test.sh

run: kernel.elf
	qemu-system-riscv64 -machine virt -bios none -kernel kernel.elf -nographic -smp 1

debug: kernel.elf
	@echo "qemu-ready"
	qemu-system-riscv64 -machine virt -bios none -kernel kernel.elf -nographic -smp 1 -s -S

HDRS = $(wildcard lib/*.h kernel/*.h)
KSRC = kernel/entry.S kernel/trap.S kernel/main.c lib/sched.c lib/trap.c lib/pmm.c

kernel.elf: $(KSRC) $(HDRS) kernel/kernel.ld
	$(CC_RV) $(RVFLAGS) -o $@ $(KSRC)


test: test/test_pmm test/test_sched test/test_trap test/test_vm
	./test/test_pmm
	./test/test_sched
	./test/test_trap
	./test/test_vm


test/test_pmm: test/test_pmm.c lib/pmm.c $(HDRS)
	gcc -Wall -o $@ $(filter %.c,$^)

test/test_sched: test/test_sched.c lib/sched.c $(HDRS)
	gcc -Wall -o $@ $(filter %.c,$^)

test/test_trap: test/test_trap.c lib/trap.c $(HDRS)
	gcc -Wall -o $@ $(filter %.c,$^)

test/test_vm: test/test_vm.c lib/vm.c lib/pmm.c $(HDRS)
	gcc -Wall -o $@ $(filter %.c,$^)

test/test_vm_debug: test/test_vm.c lib/vm.c lib/pmm.c $(HDRS)
	gcc -Wall -g -O0 -o $@ $(filter %.c,$^)

clean:
	rm -f kernel.elf out.txt test/test_pmm test/test_sched test/test_trap