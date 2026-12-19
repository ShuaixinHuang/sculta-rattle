SHELL := /bin/bash
BIN := build/sculta-rattle
.PHONY: all test native native-test clean
all: $(BIN)

$(BIN): src/main.rt Makefile
	mkdir -p build
	sed '1{/^#!\[dialect(Rust)\]$$/d;}' $< > build/main.rs
	rustc --edition=2021 -D warnings -O build/main.rs -o $@

test: $(BIN)
	python3 tests/geometry.py $(BIN)

native:
	@test -x "$(RATTLE_DIR)/build/rattle" || { echo "Set RATTLE_DIR to the bootstrapped rattle/ directory"; exit 1; }
	mkdir -p build
	cd "$(RATTLE_DIR)" && bazel build --output_groups=code //library/{core,os,access,heap,global,alloc,std}
	cd "$(RATTLE_DIR)" && build/rattle build --unproved --crate-name sculta_rattle \
	  --output "$(CURDIR)/build/sculta-rattle-native" --library-crates core,os,access,heap,global,alloc,std \
	  $$(for c in core os access heap global alloc std; do echo $$c=bazel-bin/library/$$c/$$c.rti; done) \
	  "sculta_rattle=$(CURDIR)/src/main.rt,core,std"

native-test: native
	python3 tests/geometry.py build/sculta-rattle-native

clean:
	rm -rf build
