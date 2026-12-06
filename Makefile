CC      ?= cc
CFLAGS  ?= -O2
WARN    := -std=c99 -D_DEFAULT_SOURCE -D_POSIX_C_SOURCE=200809L -D_DARWIN_C_SOURCE -Wall -Wextra -Werror -Wshadow -Wformat=2
PREFIX  ?= /usr/local
PYTHON  ?= python3
# Pattern-filled locals turn an uninitialized read into a deterministic wrong value the suite catches.
SAN     := -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all -ftrivial-auto-var-init=pattern

COMMON  := src/json.c src/config.c src/settings.c src/runtime.c
HDRS    := $(wildcard src/*.h)

all: hookc hook-bench

HOOKC   := src/hookc.c src/compact.c src/audit.c

hookc: $(HOOKC) $(COMMON) $(HDRS)
	$(CC) $(CFLAGS) $(WARN) -o $@ $(HOOKC) $(COMMON) -lm

hook-bench: src/bench.c $(COMMON) $(HDRS)
	$(CC) $(CFLAGS) $(WARN) -o $@ src/bench.c $(COMMON) -lm

test: all
	$(PYTHON) test/run_tests.py --bin .

# The same suite against ASan + UBSan builds (any sanitizer report fails the run).
asan:
	mkdir -p build-asan
	$(CC) $(SAN) $(WARN) -o build-asan/hookc $(HOOKC) $(COMMON) -lm
	$(CC) $(SAN) $(WARN) -o build-asan/hook-bench src/bench.c $(COMMON) -lm
	ASAN_OPTIONS=abort_on_error=0:exitcode=99:detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1:exitcode=99 \
		$(PYTHON) test/run_tests.py --bin build-asan --no-latency

bench: all
	$(PYTHON) benchmarks/run.py

mutate: all
	$(PYTHON) test/mutate.py

corpus:
	$(PYTHON) test/gen_corpus.py > test/corpus.jsonl
	$(PYTHON) test/gen_runtimes.py > test/runtimes.jsonl

install: all
	install -d $(DESTDIR)$(PREFIX)/bin
	install -m 755 hookc hook-bench $(DESTDIR)$(PREFIX)/bin/

clean:
	rm -rf hookc hook-bench build-asan

.PHONY: all test asan mutate bench corpus install clean
