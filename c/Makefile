# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# C layer on the PC (history journal, schema 2; canonical JSON): make test | make asan | make diff | make clean
# One compile at a time (no -j): the PC is shared with other agents.
CC ?= gcc
AR ?= ar
BUILD ?= build
OPT ?= -O2
SAN ?=
RUN ?=
CFLAGS += -std=c11 -D_GNU_SOURCE -Wall -Wextra -Werror -Wshadow -Wno-unused-parameter $(OPT) -g -Iinclude $(SAN) $(EXTRA_CFLAGS)
LDFLAGS += $(SAN) $(EXTRA_LDFLAGS)
LDLIBS += -lm

SRC := $(sort $(wildcard src/*.c))
OBJ := $(patsubst src/%.c,$(BUILD)/obj/%.o,$(SRC))
TESTS := $(sort $(wildcard tests/test_*.c))
TBIN := $(patsubst tests/%.c,$(BUILD)/%,$(TESTS))
TOOLS := $(sort $(wildcard tools/*.c))
TOOLBIN := $(patsubst tools/%.c,$(BUILD)/%,$(TOOLS))

FLAGSTAMP := $(BUILD)/.flags
$(FLAGSTAMP): FORCE
	@mkdir -p $(BUILD)
	@echo '$(CC) $(CFLAGS) $(LDFLAGS) $(LDLIBS)' | cmp -s - $@ || echo '$(CC) $(CFLAGS) $(LDFLAGS) $(LDLIBS)' > $@

all: $(BUILD)/libhv.a $(TBIN) $(TOOLBIN)

$(BUILD)/obj/%.o: src/%.c $(wildcard include/*.h) $(FLAGSTAMP)
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/libhv.a: $(OBJ)
	@rm -f $@
	$(AR) rcs $@ $^

$(BUILD)/test_%: tests/test_%.c $(BUILD)/libhv.a $(wildcard tests/*.h) $(FLAGSTAMP)
	$(CC) $(CFLAGS) -Itests $< $(BUILD)/libhv.a -o $@ $(LDFLAGS) $(LDLIBS)

$(BUILD)/%: tools/%.c $(BUILD)/libhv.a $(FLAGSTAMP)
	$(CC) $(CFLAGS) $< $(BUILD)/libhv.a -o $@ $(LDFLAGS) $(LDLIBS)

test: all
	@set -e; failed=0; for t in $(TBIN); do \
	  if $(RUN) $$t >$(BUILD)/$$(basename $$t).log 2>&1; then echo "PASS $$(basename $$t) $$(tail -n1 $(BUILD)/$$(basename $$t).log)"; \
	  else echo "FAIL $$(basename $$t)"; tail -n 30 $(BUILD)/$$(basename $$t).log; failed=1; fi; done; \
	  test $$failed = 0

asan:
	$(MAKE) BUILD=build-asan OPT=-O1 SAN="-fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=all" RUN="setarch $$(uname -m) -R" test

# differential test of the canonical JSON against Python
diff: all
	python3 tools/diff_canon.py $(BUILD)/hv-canon-tool

clean:
	rm -rf build build-asan

.PHONY: all test asan diff clean FORCE
.SECONDARY:
