test: test/test_pmm
	./test/test_pmm
test/test_pmm: test/test_pmm.c lib/pmm.c
	gcc -Wall -o $@ $^
