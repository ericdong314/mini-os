CC_RV = riscv64-linux-gnu-gcc
RVFLAGS = -Wall -ffreestanding -nostdlib -fno-pie -no-pie -mcmodel=medany -mno-relax -Wl,--build-id=none -T kernel/kernel.ld

kernel.elf: kernel/entry.S kernel/main.c kernel/kernel.ld
	$(CC_RV) $(RVFLAGS) -o $@ kernel/entry.S kernel/main.c

run: kernel.elf
	qemu-system-riscv64 -machine virt -bios none -kernel kernel.elf -nographic -smp 1

test: test/test_pmm
	./test/test_pmm
test/test_pmm: test/test_pmm.c lib/pmm.c
	gcc -Wall -o $@ $^
