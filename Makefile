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

.PHONY: showcase-test showcase-video
showcase-test:
	mkdir -p build
	python3 showcase/check.py

build/depth.so: showcase/depth.cpp
	mkdir -p build
	$(CXX) -std=c++17 -O3 -shared -fPIC $< -o $@

showcase-video: LANG_FLAG = --en
showcase-video: MOVIE = Sculta-Rattle-EN
showcase-video-zh: MOVIE = Sculta-Rattle
.PHONY: showcase-video-zh
showcase-video showcase-video-zh: showcase-test build/depth.so
	set -o pipefail; python3 showcase/render.py $(LANG_FLAG) | ffmpeg -y -loglevel error -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 25 -i - -an -c:v libx264 -threads 4 -preset veryfast -crf 24 -pix_fmt yuv420p build/silent.mp4
	ffmpeg -y -loglevel error -i build/silent.mp4 -i build/music.wav -c:v copy -c:a aac -movflags faststart showcase/$(MOVIE).mp4
