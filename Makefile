SHELL := /bin/bash
BIN := build/sculta-rattle
.PHONY: all test native native-test clean
all: $(BIN)

$(BIN): src/main.rt Makefile
	mkdir -p build
	@command -v rustc >/dev/null || { echo "Install rustc or open studio/index.html in a browser"; exit 1; }
	sed '1{/^#!\[dialect(Rust)\][[:space:]]*$$/d;}' $< > build/main.rs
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
	@python3 -c "import numpy" || { echo "Install Python 3 and NumPy (python3 -m pip install numpy)"; exit 1; }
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

.PHONY: studio studio-test
studio: showcase-test
	python3 showcase/pack.py
	python3 studio/pack.py

studio-test: studio
	python3 tests/studio.py

# Keep the original engine isolated from the dependency-free geometry build.
FORMA_REV := bbd102391bb58932fdbcc3a5865486ccb5245487
ENGINE := build/forma-$(FORMA_REV)
CARGO_ENGINE = cargo --config 'build.target-dir="$(abspath build/engine-target)"'
.PHONY: engine-source full full-test studio-full
engine-source: $(ENGINE)/.ready

$(ENGINE)/.ready:
	mkdir -p build
	git init -q $(ENGINE)
	git -C $(ENGINE) fetch --depth=1 https://github.com/ShuaixinHuang/forma.git $(FORMA_REV)
	git -C $(ENGINE) checkout --detach FETCH_HEAD
	test "$$(git -C $(ENGINE) rev-parse HEAD)" = "$(FORMA_REV)"
	touch $@

full: $(BIN) engine-source
	$(CARGO_ENGINE) build --manifest-path $(ENGINE)/Cargo.toml --release --locked -p forma-cli -p forma-server -p forma-mcp
	for name in forma forma-server forma-mcp; do ln -sfn engine-target/release/$$name build/$$name; done
	install -m755 tools/sculta.sh build/sculta

full-test: full test
	$(CARGO_ENGINE) test --manifest-path $(ENGINE)/Cargo.toml --locked
	python3 tests/full.py

studio-full: studio engine-source
	$(CARGO_ENGINE) build --manifest-path $(ENGINE)/Cargo.toml --locked --profile wasm-release -p forma-wasm --target wasm32-unknown-unknown
	python3 studio/full.py
