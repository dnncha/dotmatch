SHELL := /bin/bash
.SHELLFLAGS := -o pipefail -ec
PYTHON ?= python3
TYPED_PYTHON_SOURCES ?= \
	python/dotmatch \
	python/quickdna \
	python/tests/typecheck_api.py \
	python/tests/expect.py \
	python/tests/test_doctests.py \
	python/tests/test_examples_typed.py \
	python/tests/test_invariants.py \
	python/tests/test_scientific_invariants.py \
	python/tests/test_scientific_fuzz.py \
	examples/python/typed_quickstart.py \
	scripts/bench_python_api.py \
	scripts/check_mutation_sensitivity.py
TYPE_PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,$(PYTHON))
PYTHON39 ?= /usr/bin/python3
CC ?= cc
CXX ?= c++
CFLAGS ?= -O3 -std=c11 -Wall -Wextra -Wpedantic -Iinclude
CXXFLAGS ?= -O3 -std=c++11 -Wall -Wextra -Iinclude
LDFLAGS ?=
ZLIB_LIBS ?= -lz
PTHREAD_LIBS ?= -pthread
DOTMATCH_VERSION ?= $(shell python3 -c 'import pathlib; print(next(line.split("\"")[1] for line in pathlib.Path("pyproject.toml").read_text(encoding="utf-8").splitlines() if line.startswith("version = ")))')
DOTMATCH_VERSION_CFLAGS := -DDOTMATCH_VERSION=\"$(DOTMATCH_VERSION)\"
COVERAGE_CC ?= clang
LLVM_PROFDATA ?= $(shell command -v llvm-profdata 2>/dev/null || xcrun --find llvm-profdata 2>/dev/null)
LLVM_COV ?= $(shell command -v llvm-cov 2>/dev/null || xcrun --find llvm-cov 2>/dev/null)
UNAME_S := $(shell uname -s)
UNAME_M := $(shell uname -m)
# Opt out with DOTMATCH_DISABLE_AVX2=1 when the toolchain march (for example
# Bioconda osx-64 -march=core2) cannot accept an unconditional -mavx2 append.
ifeq ($(UNAME_M),x86_64)
ifneq ($(DOTMATCH_DISABLE_AVX2),1)
CFLAGS += -mavx2
CXXFLAGS += -mavx2
endif
endif
ifeq ($(UNAME_S),Darwin)
SHARED_EXT := dylib
DOTMATCH_SHARED_FLAGS := -dynamiclib -install_name @rpath/libdotmatch.dylib
QDALIGN_SHARED_FLAGS := -dynamiclib -install_name @rpath/libqdalign.dylib
else
SHARED_EXT := so
DOTMATCH_SHARED_FLAGS := -shared
QDALIGN_SHARED_FLAGS := -shared
endif

.PHONY: all clean test cli-test coverage strict lint-c fuzz-smoke fuzz-long netcheck inner gate nightly hooks dev-env mutation-c mutation-c-changed libfuzz-fastq web-audit bench bench-batch bench-small bench-native-matrix bench-10x-control figures bench-real-report bench-gpu gpu-report gpu-evidence-gate bench-barcode-demux bench-barcode-panel-design bench-barcode-demux-competitors bench-barcode-comparison barcode-autopsy-demo barcode-panel-design-gate barcode-validation-ready barcode-comparison-report barcode-comparison-gate barcode-demux-report barcode-competitor-env fetch-barcode-demo fetch-barcode-demo-claim fetch-sanson-crispr fetch-10x-bcl-demo bench-bcl-small bench-bcl-10x bench-bcl-real bench-bcl-real-repeated bcl-figures bcl-competitor-env bcl-linux-env bcl-tiny-public-gate bcl-comparison-gate fetch-oligo-adapter-demo bench-oligo-adapter bench-oligo-adapter-public oligo-adapter-smoke-gate oligo-adapter-public-gate fetch-amplicon-panel-demo bench-amplicon-panel bench-amplicon-panel-public amplicon-panel-smoke-gate amplicon-panel-public-gate fetch-feature-barcode-demo bench-feature-barcode bench-feature-barcode-public feature-barcode-smoke-gate feature-barcode-public-gate fetch-perturb-seq-demo bench-perturb-seq bench-perturb-seq-public perturb-seq-smoke-gate perturb-seq-public-gate bench-perturb-seq-case-study-public perturb-seq-case-study-fixture-gate perturb-seq-case-study-public-gate bench-public-crispr-small bench-public-crispr bench-public-crispr-competitors bench-public-crispr-repeated bench-public-crispr-scaling bench-real-competitors bench-crispr-comparison bench-crispr-hamming-k23 crispr-comparison-report crispr-comparison-gate count-agreement count-agreement-comparison validate-public-crispr-edlib validate-crispr-comparison-edlib public-crispr-report public-crispr-evidence-gate public-crispr-smoke-gate competitor-env edlib edlib-tools bench-edlib-native benchmark-report benchmark-report-native native-exact-gate evidence-gallery evidence-gallery-ready repro repro-small asan shared python-test python-package-test typecheck lint examples-test compat39 scientific-tests mutation-scientific quality workflow-integration-test docs-ready repository-ready release-ready pretag-ready assay-evidence-ready scientific-readiness-ready alphabet-policy-ready citation-metadata-ready native-comparator-scope-ready workflow-examples-ready workflow-adoption-status reviewer-readiness-ready distribution-record-ready bioconda-recipe-ready distribution-channels download-metrics joss-paper-ready agent-discovery-ready

all: dotmatch libdotmatch.a qda libqdalign.a

build:
	mkdir -p build

build/qdalign.o: src/qdalign.c include/qdalign.h | build
	$(CC) $(CFLAGS) -c src/qdalign.c -o $@

libdotmatch.a: build/qdalign.o
	ar rcs $@ $^

libqdalign.a: build/qdalign.o
	ar rcs $@ $^

build/qdalign.pic.o: src/qdalign.c include/qdalign.h | build
	$(CC) $(CFLAGS) -fPIC -c src/qdalign.c -o $@

libdotmatch.$(SHARED_EXT): build/qdalign.pic.o
	$(CC) $(DOTMATCH_SHARED_FLAGS) $^ -o $@ $(LDFLAGS)

libqdalign.$(SHARED_EXT): build/qdalign.pic.o
	$(CC) $(QDALIGN_SHARED_FLAGS) $^ -o $@ $(LDFLAGS)

shared: libdotmatch.$(SHARED_EXT) libqdalign.$(SHARED_EXT)

ifeq ($(UNAME_S),Darwin)
METAL_OBJ = build/qdmetal.o
METAL_LIBS = -framework Foundation -framework Metal
build/qdmetal.o: src/qdmetal.mm include/qdmetal.h | build
	$(CXX) $(CXXFLAGS) -std=c++11 -c src/qdmetal.mm -o $@
else
METAL_OBJ = build/qdmetal_stub.o
METAL_LIBS =
build/qdmetal_stub.o: src/qdmetal_stub.c include/qdmetal.h | build
	$(CC) $(CFLAGS) -c src/qdmetal_stub.c -o $@
endif

METAL_CXX_LIBS = $(if $(filter Darwin,$(UNAME_S)),-lc++,)

ifeq ($(UNAME_S),Darwin)
COVERAGE_METAL_OBJ = build/coverage/qdmetal.o
else
COVERAGE_METAL_OBJ = build/coverage/qdmetal_stub.o
endif

build/coverage/qdmetal.o: src/qdmetal.mm include/qdmetal.h | build/coverage
	$(CXX) $(CXXFLAGS) -O0 -g -std=c++11 -fprofile-instr-generate -fcoverage-mapping -c src/qdmetal.mm -o $@

build/coverage/qdmetal_stub.o: src/qdmetal_stub.c include/qdmetal.h | build/coverage
	$(COVERAGE_CC) -O0 -g -std=c11 -Wall -Wextra -Wpedantic -Iinclude -fprofile-instr-generate -fcoverage-mapping -c src/qdmetal_stub.c -o $@

build/coverage:
	mkdir -p build/coverage

dotmatch: src/qda.c src/target_table.h build/qdalign.o $(METAL_OBJ) include/qdalign.h include/qdmetal.h Makefile
	$(CC) $(CFLAGS) $(DOTMATCH_VERSION_CFLAGS) src/qda.c build/qdalign.o $(METAL_OBJ) -o $@ $(LDFLAGS) $(ZLIB_LIBS) $(PTHREAD_LIBS) $(METAL_LIBS) $(METAL_CXX_LIBS)

qda: src/qda.c src/target_table.h build/qdalign.o $(METAL_OBJ) include/qdalign.h include/qdmetal.h Makefile
	$(CC) $(CFLAGS) $(DOTMATCH_VERSION_CFLAGS) src/qda.c build/qdalign.o $(METAL_OBJ) -o $@ $(LDFLAGS) $(ZLIB_LIBS) $(PTHREAD_LIBS) $(METAL_LIBS) $(METAL_CXX_LIBS)

build/test_qdalign: tests/test_qdalign.c build/qdalign.o include/qdalign.h | build
	$(CC) $(CFLAGS) tests/test_qdalign.c build/qdalign.o -o $@ $(LDFLAGS)

build/test_qdalign_threshold_alloc: tests/test_qdalign_threshold_alloc.c src/qdalign.c include/qdalign.h | build
	$(CC) $(CFLAGS) tests/test_qdalign_threshold_alloc.c -o $@ $(LDFLAGS)

test: build/test_qdalign build/test_qdalign_threshold_alloc
	./build/test_qdalign
	./build/test_qdalign_threshold_alloc

cli-test: dotmatch
	sh tests/test_cli_fastq.sh
	DOTMATCH_BIN="$(CURDIR)/dotmatch" python3 tests/test_audit_equivalence.py
	PYTHONPATH=python DOTMATCH_BIN="$(CURDIR)/dotmatch" python3 tests/test_native_fastq_validation.py
	DOTMATCH_BIN="$(CURDIR)/dotmatch" python3 tests/test_guide_counter_compatibility.py
	python3 tests/test_mageck_count_equivalence.py
	python3 tests/test_mageck_test_equivalence.py
	python3 scripts/independent_evaluation_packet.py --help >/dev/null
	python3 tests/test_independent_evaluation_packet.py
	python3 tests/test_yusa_independent_evaluation_request.py
	sh tests/test_crispr_example_expected.sh

coverage:
	test -n "$(LLVM_PROFDATA)"
	test -n "$(LLVM_COV)"
	rm -rf build/coverage
	mkdir -p build/coverage
	$(COVERAGE_CC) -O0 -g -std=c11 -Wall -Wextra -Wpedantic -Iinclude -fprofile-instr-generate -fcoverage-mapping -c src/qdalign.c -o build/coverage/qdalign.o
	$(COVERAGE_CC) -O0 -g -std=c11 -Wall -Wextra -Wpedantic -Iinclude -fprofile-instr-generate -fcoverage-mapping tests/test_qdalign.c build/coverage/qdalign.o -o build/coverage/test_qdalign
	LLVM_PROFILE_FILE=build/coverage/test-%p.profraw ./build/coverage/test_qdalign
	$(MAKE) $(COVERAGE_METAL_OBJ)
	$(COVERAGE_CC) -O0 -g -std=c11 -Wall -Wextra -Wpedantic -Iinclude $(DOTMATCH_VERSION_CFLAGS) -fprofile-instr-generate -fcoverage-mapping src/qda.c build/coverage/qdalign.o $(COVERAGE_METAL_OBJ) -o build/coverage/dotmatch $(ZLIB_LIBS) $(PTHREAD_LIBS) $(METAL_LIBS) $(METAL_CXX_LIBS)
	LLVM_PROFILE_FILE=build/coverage/cli-%p.profraw DOTMATCH_BIN="$(CURDIR)/build/coverage/dotmatch" sh tests/test_cli_fastq.sh
	LLVM_PROFILE_FILE=build/coverage/fastq-validation-%p.profraw PYTHONPATH=python DOTMATCH_BIN="$(CURDIR)/build/coverage/dotmatch" python3 tests/test_native_fastq_validation.py
	LLVM_PROFILE_FILE=build/coverage/guide-counter-%p.profraw DOTMATCH_BIN="$(CURDIR)/build/coverage/dotmatch" python3 tests/test_guide_counter_compatibility.py
	$(LLVM_PROFDATA) merge -sparse build/coverage/*.profraw -o build/coverage/coverage.profdata
	$(LLVM_COV) report build/coverage/test_qdalign -object build/coverage/dotmatch -instr-profile=build/coverage/coverage.profdata --sources src/qdalign.c --sources src/qda.c --show-branch-summary | tee build/coverage/coverage.txt
	$(LLVM_COV) export build/coverage/test_qdalign -object build/coverage/dotmatch -instr-profile=build/coverage/coverage.profdata --sources src/qdalign.c --sources src/qda.c > build/coverage/coverage.json
	$(LLVM_COV) show build/coverage/test_qdalign -object build/coverage/dotmatch -instr-profile=build/coverage/coverage.profdata --sources src/qdalign.c --sources src/qda.c -format=html -output-dir=build/coverage/html
	python3 scripts/print_line_coverage.py build/coverage/coverage.json

build/bench: tools/bench.c build/qdalign.o include/qdalign.h | build
	$(CC) $(CFLAGS) tools/bench.c build/qdalign.o -o $@ $(LDFLAGS)

bench: build/bench
	./build/bench

build/bench_batch: tools/bench_batch.c build/qdalign.o include/qdalign.h | build
	$(CC) $(CFLAGS) tools/bench_batch.c build/qdalign.o -o $@ $(LDFLAGS)

bench-batch: build/bench_batch
	./build/bench_batch

build/bench_hamming_control: tools/bench_hamming_control.c build/qdalign.o include/qdalign.h | build
	$(CC) $(CFLAGS) tools/bench_hamming_control.c build/qdalign.o -o $@ $(LDFLAGS)

bench-10x-control: build/bench_hamming_control
	./build/bench_hamming_control $${DOTMATCH_10X_READS:-1000000} $${DOTMATCH_10X_TARGETS:-4096} $${DOTMATCH_10X_LENGTH:-20} $${DOTMATCH_10X_K:-1} $${DOTMATCH_10X_REPEATS:-5}

ifeq ($(UNAME_S),Darwin)
build/bench_gpu_metal: tools/bench_gpu_metal.mm build/qdalign.o include/qdalign.h | build
	$(CXX) $(CXXFLAGS) tools/bench_gpu_metal.mm build/qdalign.o -o $@ $(LDFLAGS) -framework Foundation -framework Metal

build/bench_gpu_crispr_metal: tools/bench_gpu_crispr_metal.mm build/qdalign.o include/qdalign.h | build
	$(CXX) $(CXXFLAGS) tools/bench_gpu_crispr_metal.mm build/qdalign.o -o $@ $(LDFLAGS) $(ZLIB_LIBS) -framework Foundation -framework Metal
else
build/bench_gpu_metal: | build
	@printf '#!/bin/sh\necho "Metal GPU benchmark unavailable on %s" >&2\nexit 127\n' "$(UNAME_S)" > $@
	@chmod +x $@

build/bench_gpu_crispr_metal: | build
	@printf '#!/bin/sh\necho "Metal CRISPR GPU benchmark unavailable on %s" >&2\nexit 127\n' "$(UNAME_S)" > $@
	@chmod +x $@
endif

bench-gpu: build/bench_gpu_metal build/bench_gpu_crispr_metal
	python3 scripts/bench_gpu.py --metal-bin "$(CURDIR)/build/bench_gpu_metal"
	python3 scripts/bench_gpu_crispr.py --metal-bin "$(CURDIR)/build/bench_gpu_crispr_metal"
	python3 scripts/generate_gpu_report.py

gpu-report:
	python3 scripts/generate_gpu_report.py

bench-crispr-cpu-metal: dotmatch
	DOTMATCH_NATIVE_CLI="$(CURDIR)/dotmatch" python3 scripts/bench_crispr_cpu_metal.py

crispr-cpu-metal-report:
	python3 scripts/generate_crispr_cpu_metal_report.py

gpu-evidence-gate:
	python3 scripts/check_gpu_evidence_gate.py

edlib:
	python3 scripts/fetch_edlib.py

build/bench_edlib_native: tools/bench_edlib_native.cpp build/qdalign.o include/qdalign.h | build edlib
	$(CXX) $(CXXFLAGS) -Ibuild/edlib/edlib/include tools/bench_edlib_native.cpp build/qdalign.o build/edlib/edlib/src/edlib.cpp -o $@ $(LDFLAGS)

build/dotmatch_edlib_validate: tools/dotmatch_edlib_validate.cpp build/qdalign.o include/qdalign.h | build edlib
	$(CXX) $(CXXFLAGS) -Ibuild/edlib/edlib/include tools/dotmatch_edlib_validate.cpp build/qdalign.o build/edlib/edlib/src/edlib.cpp -o $@ $(LDFLAGS) $(ZLIB_LIBS) $(PTHREAD_LIBS)

build/bench_real_edlib: tools/bench_real_edlib.cpp build/qdalign.o include/qdalign.h | build edlib
	$(CXX) $(CXXFLAGS) -Ibuild/edlib/edlib/include tools/bench_real_edlib.cpp build/qdalign.o build/edlib/edlib/src/edlib.cpp -o $@ $(LDFLAGS) $(ZLIB_LIBS)

edlib-tools: build/dotmatch_edlib_validate

bench-edlib-native: build/bench_edlib_native
	./build/bench_edlib_native

bench-small: build/bench_edlib_native
	./build/bench_edlib_native 100

bench-native-matrix: build/bench_edlib_native
	DOTMATCH_NATIVE_MATRIX=full DOTMATCH_NATIVE_REPORT_READS=$${DOTMATCH_NATIVE_REPORT_READS:-1000} python3 scripts/generate_native_benchmark_report.py

figures: benchmark-report-native

bench-real-report: dotmatch build/bench_real_edlib
	python3 scripts/generate_real_benchmark_report.py

bench-barcode-demux: dotmatch
	python3 scripts/bench_barcode_demux.py --run-hash-splitter
	python3 scripts/bench_barcode_demux.py --fixture-kind levenshtein --barcode-length 8 --k 1 --metric levenshtein --workflow-name synthetic_levenshtein_one_edit_fixture --run-levenshtein-splitter --append
	python3 scripts/generate_barcode_demux_report.py

bench-barcode-panel-design:
	python3 scripts/bench_barcode_panel_design.py

barcode-panel-design-gate:
	python3 scripts/check_barcode_panel_design_gate.py

barcode-competitor-env:
	sh scripts/install_barcode_competitors.sh

bench-barcode-demux-competitors: dotmatch barcode-competitor-env
	PATH="$(CURDIR)/build/barcode-competitors/bin:$$PATH" python3 scripts/bench_barcode_demux.py --run-cutadapt --run-hash-splitter
	python3 scripts/generate_barcode_demux_report.py

fetch-barcode-demo:
	python3 scripts/fetch_srp009896_barcode_demo.py --metadata-only --use-public-example-barcodes

fetch-barcode-demo-claim:
	python3 scripts/fetch_srp009896_barcode_demo.py --require-barcodes --subsample "$${DOTMATCH_BARCODE_COMPARISON_SUBSAMPLE:-100000}" $${DOTMATCH_BARCODE_COMPARISON_BARCODES:+--barcodes-file "$$DOTMATCH_BARCODE_COMPARISON_BARCODES"} $${DOTMATCH_BARCODE_COMPARISON_BARCODES_URL:+--barcodes-url "$$DOTMATCH_BARCODE_COMPARISON_BARCODES_URL"} $${DOTMATCH_BARCODE_COMPARISON_USE_PUBLIC_EXAMPLE:+--use-public-example-barcodes} --barcode-start "$${DOTMATCH_BARCODE_START:-1}" $${DOTMATCH_BARCODE_LENGTH:+--barcode-length "$$DOTMATCH_BARCODE_LENGTH"}

bench-barcode-comparison: dotmatch barcode-competitor-env fetch-barcode-demo-claim
	PATH="$(CURDIR)/build/barcode-competitors/bin:$$PATH" python3 scripts/bench_barcode_demux.py --reads "$$(python3 -c 'import json;print(json.load(open("examples/barcode_demux/data/metadata.json"))["runs"][0]["local_fastq"])')" --barcodes "$$(python3 -c 'import json;print(json.load(open("examples/barcode_demux/data/metadata.json"))["barcodes"])')" --barcode-start "$${DOTMATCH_BARCODE_START:-1}" --barcode-length "$$(python3 -c 'import json;m=json.load(open("examples/barcode_demux/data/metadata.json"));print(m.get("barcode_length") or ("auto" if m.get("barcode_length_mode") == "auto" else 8))')" --k "$${DOTMATCH_BARCODE_K:-0}" --metric "$${DOTMATCH_BARCODE_METRIC:-hamming}" --workflow-name real_srp009896_inline_barcode --run-cutadapt --run-hash-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}"
	mkdir -p benchmarks/work/barcode_demux
	python3 -c 'import json; p=json.load(open("examples/barcode_demux/data/metadata.json"))["barcodes"]; out="benchmarks/work/barcode_demux/barcodes.length8.tsv"; open(out,"w").write("".join(line for line in open(p) if len((line.rstrip("\n").split("\t") if "\t" in line else line.rstrip("\n").split(","))[1]) == 8)); print(out)'
	PATH="$(CURDIR)/build/barcode-competitors/bin:$$PATH" python3 scripts/bench_barcode_demux.py --reads "$$(python3 -c 'import json;print(json.load(open("examples/barcode_demux/data/metadata.json"))["runs"][0]["local_fastq"])')" --barcodes benchmarks/work/barcode_demux/barcodes.length8.tsv --barcode-start "$${DOTMATCH_BARCODE_START:-1}" --barcode-length 8 --k 1 --metric hamming --workflow-name real_srp009896_inline_barcode_fixed8_k1 --run-cutadapt --run-hamming-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}" --append
	python3 scripts/bench_barcode_demux.py --fixture-kind levenshtein --barcode-length 8 --k 1 --metric levenshtein --records "$${DOTMATCH_BARCODE_LEVENSHTEIN_RECORDS:-20000}" --workflow-name synthetic_levenshtein_one_edit_fixture --run-levenshtein-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}" --append
	python3 scripts/generate_barcode_demux_report.py

barcode-autopsy-demo: dotmatch
	mkdir -p examples/barcode_autopsy
	cp examples/barcode_demux/data/barcodes.tsv examples/barcode_autopsy/barcodes.tsv
	PYTHONPATH=python DOTMATCH_NATIVE_CLI="$(CURDIR)/dotmatch" python3 -m dotmatch.cli barcode autopsy --barcodes examples/barcode_demux/data/barcodes.tsv --reads examples/barcode_demux/data/SRR391079.subsample100000.fastq.gz --scan-starts 0:12 --barcode-length auto --sample-reads 100000 --k-values 0,1 --out-dir examples/barcode_autopsy/results
	cp examples/barcode_autopsy/results/report.html examples/barcode_autopsy/report.html
	cp examples/barcode_autopsy/results/report.md examples/barcode_autopsy/report.md

barcode-validation-ready:
	python3 scripts/check_barcode_science_readiness.py
	python3 scripts/check_barcode_failure_fixtures.py

barcode-comparison-report:
	python3 scripts/generate_barcode_demux_report.py

barcode-comparison-gate:
	python3 scripts/check_barcode_comparison_gate.py

fetch-sanson-crispr:
	python3 scripts/fetch_sanson_brunello_demo.py --subsample "$${DOTMATCH_SANSON_SUBSAMPLE:-100000}"

fetch-10x-bcl-demo:
	python3 scripts/fetch_10x_tiny_bcl.py --extract

barcode-demux-report:
	python3 scripts/generate_barcode_demux_report.py

bench-bcl-small: dotmatch
	python3 scripts/bench_bcl_demux.py
	python3 scripts/generate_bcl_demux_report.py

bench-bcl-10x: dotmatch fetch-10x-bcl-demo
	python3 scripts/bench_bcl_demux.py --run-folder examples/bcl_demux/data/cellranger-tiny-bcl-1.2.0 --sample-sheet examples/bcl_demux/data/cellranger-tiny-bcl-samplesheet.normalized.csv --workflow-name public_10x_tiny_bcl --detect-competitors --run-installed-competitors --threads "$${DOTMATCH_BCL_THREADS:-1}" --gzip-level "$${DOTMATCH_BCL_GZIP_LEVEL:-1}"
	python3 scripts/generate_bcl_demux_report.py

bench-bcl-real: dotmatch
	test -n "$$DOTMATCH_BCL_RUN_FOLDER"
	test -n "$$DOTMATCH_BCL_SAMPLE_SHEET"
	python3 scripts/bench_bcl_demux.py --run-folder "$$DOTMATCH_BCL_RUN_FOLDER" --sample-sheet "$$DOTMATCH_BCL_SAMPLE_SHEET" --workflow-name real_bcl_user_supplied --detect-competitors --run-installed-competitors --threads "$${DOTMATCH_BCL_THREADS:-1}" --gzip-level "$${DOTMATCH_BCL_GZIP_LEVEL:-1}"
	python3 scripts/generate_bcl_demux_report.py

bench-bcl-real-repeated: dotmatch
	test -n "$$DOTMATCH_BCL_RUN_FOLDER"
	test -n "$$DOTMATCH_BCL_SAMPLE_SHEET"
	python3 scripts/run_bcl_repeated.py --run-folder "$$DOTMATCH_BCL_RUN_FOLDER" --sample-sheet "$$DOTMATCH_BCL_SAMPLE_SHEET" --workflow-name real_bcl_user_supplied --detect-competitors --run-installed-competitors --threads "$${DOTMATCH_BCL_THREADS:-1}" --gzip-level "$${DOTMATCH_BCL_GZIP_LEVEL:-1}" --repeats "$${DOTMATCH_BCL_REPEATS:-5}"

bcl-figures:
	python3 scripts/generate_bcl_demux_report.py

bcl-competitor-env:
	sh scripts/check_bcl_competitors.sh

bcl-linux-env:
	sh scripts/check_bcl_linux_env.sh

bcl-tiny-public-gate:
	python3 scripts/check_bcl_tiny_public_gate.py

bcl-comparison-gate:
	python3 scripts/check_bcl_comparison_gate.py

bench-oligo-adapter: dotmatch
	python3 scripts/bench_oligo_adapter.py

fetch-oligo-adapter-demo:
	python3 scripts/fetch_public_oligo_adapter_demo.py --records "$${DOTMATCH_OLIGO_ADAPTER_SUBSAMPLE:-10000}"

bench-oligo-adapter-public: dotmatch fetch-oligo-adapter-demo
	python3 scripts/bench_oligo_adapter.py --include-public --metadata examples/oligo_adapter/data/metadata.json

oligo-adapter-smoke-gate:
	python3 scripts/check_oligo_adapter_gate.py

oligo-adapter-public-gate:
	python3 scripts/check_oligo_adapter_gate.py --public

bench-amplicon-panel: dotmatch
	python3 scripts/bench_amplicon_panel.py

fetch-amplicon-panel-demo:
	python3 scripts/fetch_nfcore_amplicon_panel_demo.py --records "$${DOTMATCH_AMPLICON_PANEL_SUBSAMPLE:-20000}"

bench-amplicon-panel-public: dotmatch fetch-amplicon-panel-demo
	python3 scripts/bench_amplicon_panel.py --include-public --metadata examples/amplicon_panel/data/metadata.json

amplicon-panel-smoke-gate:
	python3 scripts/check_amplicon_panel_gate.py

amplicon-panel-public-gate:
	python3 scripts/check_amplicon_panel_gate.py --public

bench-feature-barcode: dotmatch
	python3 scripts/bench_feature_barcode.py

fetch-feature-barcode-demo:
	python3 scripts/fetch_10x_feature_barcode_demo.py --records "$${DOTMATCH_FEATURE_BARCODE_SUBSAMPLE:-20000}"

bench-feature-barcode-public: dotmatch fetch-feature-barcode-demo
	python3 scripts/bench_feature_barcode.py --include-public --metadata examples/feature_barcode/data/metadata.json

feature-barcode-smoke-gate:
	python3 scripts/check_feature_barcode_gate.py

feature-barcode-public-gate:
	python3 scripts/check_feature_barcode_gate.py

bench-perturb-seq: dotmatch
	python3 scripts/bench_perturb_seq.py

fetch-perturb-seq-demo:
	python3 scripts/fetch_10x_crispr_guide_demo.py --records "$${DOTMATCH_PERTURB_SEQ_SUBSAMPLE:-20000}"

bench-perturb-seq-public: dotmatch fetch-perturb-seq-demo
	python3 scripts/bench_perturb_seq.py --include-public --metadata examples/perturb_seq/data/metadata.json

perturb-seq-smoke-gate:
	python3 scripts/check_perturb_seq_gate.py

perturb-seq-public-gate:
	python3 scripts/check_perturb_seq_gate.py --public

bench-perturb-seq-case-study-public: dotmatch
	python3 scripts/run_perturb_seq_gse146194.py public --dotmatch ./dotmatch
	python3 scripts/check_perturb_seq_gse146194.py --require-public --require-work

perturb-seq-case-study-fixture-gate: dotmatch
	python3 scripts/run_perturb_seq_gse146194.py fixture --dotmatch ./dotmatch
	python3 scripts/check_perturb_seq_gse146194.py --require-fixture-work

perturb-seq-case-study-public-gate:
	python3 scripts/check_perturb_seq_gse146194.py --require-public

bench-public-crispr-small: dotmatch
	python3 scripts/run_public_crispr_benchmark.py --small

bench-public-crispr: dotmatch
	python3 scripts/run_public_crispr_benchmark.py

competitor-env:
	sh scripts/install_competitors.sh

bench-public-crispr-competitors: dotmatch competitor-env
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/run_public_crispr_benchmark.py --small --run-mageck --run-cutadapt --run-bowtie2 --run-guide-counter

bench-public-crispr-repeated: dotmatch competitor-env
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/run_public_crispr_repeated.py --run-mageck --run-guide-counter

bench-public-crispr-scaling: dotmatch competitor-env
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/bench_public_crispr_sample_scaling.py --run-guide-counter

bench-real-competitors: dotmatch competitor-env
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" DOTMATCH_PUBLIC_SUBSAMPLE=$${DOTMATCH_PUBLIC_SUBSAMPLE:-10000} python3 scripts/run_public_crispr_benchmark.py --small --run-mageck --run-cutadapt --run-bowtie2 --run-guide-counter
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/compare_count_tables.py
	python3 scripts/generate_public_crispr_report.py
	python3 scripts/check_public_crispr_claim_gate.py
	PATH="$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/bench_barcode_demux.py --reads examples/barcode_demux/data/SRR391079.subsample100000.fastq.gz --barcodes examples/barcode_demux/data/barcodes.tsv --barcode-start 1 --barcode-length auto --k 0 --metric hamming --workflow-name real_srp009896_inline_barcode --run-cutadapt --run-hash-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}"
	mkdir -p benchmarks/work/barcode_demux
	python3 -c 'out="benchmarks/work/barcode_demux/barcodes.length8.tsv"; open(out,"w").write("".join(line for line in open("examples/barcode_demux/data/barcodes.tsv") if len((line.rstrip("\n").split("\t") if "\t" in line else line.rstrip("\n").split(","))[1]) == 8)); print(out)'
	PATH="$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/bench_barcode_demux.py --reads examples/barcode_demux/data/SRR391079.subsample100000.fastq.gz --barcodes benchmarks/work/barcode_demux/barcodes.length8.tsv --barcode-start 1 --barcode-length 8 --k 1 --metric hamming --workflow-name real_srp009896_inline_barcode_fixed8_k1 --run-cutadapt --run-hamming-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}" --append
	python3 scripts/bench_barcode_demux.py --fixture-kind levenshtein --barcode-length 8 --k 1 --metric levenshtein --records "$${DOTMATCH_BARCODE_LEVENSHTEIN_RECORDS:-20000}" --workflow-name synthetic_levenshtein_one_edit_fixture --run-levenshtein-splitter --repeats "$${DOTMATCH_BARCODE_REPEATS:-5}" --append
	python3 scripts/generate_barcode_demux_report.py
	python3 scripts/check_barcode_comparison_gate.py

count-agreement:
	python3 scripts/compare_count_tables.py

validate-public-crispr-edlib: dotmatch edlib-tools
	python3 scripts/validate_public_crispr_edlib.py

validate-crispr-comparison-edlib: dotmatch edlib-tools
	python3 scripts/validate_crispr_comparison_edlib.py

bench-crispr-comparison: dotmatch competitor-env
	PATH="$(CURDIR)/build/guide-counter/bin:$(CURDIR)/build/competitor-env/bin:$$PATH" python3 scripts/run_crispr_comparison_repeated.py --run-mageck --run-guide-counter $${DOTMATCH_COMPARISON_FULL:+--full}

bench-crispr-hamming-k23: dotmatch
	python3 scripts/run_crispr_hamming_k23_comparison.py --manifest examples/crispr_sanson_brunello/data/manifest.json --requested-records-per-sample "$${DOTMATCH_K23_RECORDS_PER_SAMPLE:-100000}"

count-agreement-comparison:
	python3 scripts/compare_crispr_comparison_counts.py

crispr-comparison-report:
	python3 scripts/generate_crispr_comparison_report.py

crispr-comparison-gate:
	python3 scripts/check_crispr_comparison_gate.py --require-hamming-k23-comparator 2 --require-hamming-k23-comparator 3

public-crispr-report:
	python3 scripts/generate_public_crispr_report.py

public-crispr-evidence-gate:
	python3 scripts/check_public_crispr_claim_gate.py

public-crispr-smoke-gate:
	python3 scripts/check_public_crispr_claim_gate.py --smoke

benchmark-report: shared build/bench_batch
	python3 scripts/generate_benchmark_report.py

benchmark-report-native: build/bench_edlib_native
	python3 scripts/generate_native_benchmark_report.py

native-exact-gate:
	python3 scripts/check_native_exact_gate.py

.PHONY: hamming-seed-layout-gate hamming-seed-layout-report
hamming-seed-layout-gate:
	python3 scripts/report_hamming_seed_layout.py --check

hamming-seed-layout-report:
	python3 scripts/report_hamming_seed_layout.py

.PHONY: guide-counter-gate guide-counter-report
guide-counter-gate:
	python3 scripts/report_guide_counter.py --check

guide-counter-report:
	python3 scripts/report_guide_counter.py

evidence-gallery:
	python3 scripts/generate_evidence_gallery.py

evidence-gallery-ready:
	python3 scripts/check_evidence_gallery.py

python-test: shared | dev-env
	DOTMATCH_LIB=$(CURDIR)/libdotmatch.$(SHARED_EXT) PYTHONPATH=$(CURDIR)/python $(TYPE_PYTHON) -m pytest python/tests

typecheck: | dev-env
	MYPYPATH=$(CURDIR)/python $(TYPE_PYTHON) -m mypy
	$(TYPE_PYTHON) -m pyright

lint: | dev-env
	$(TYPE_PYTHON) -m ruff check $(TYPED_PYTHON_SOURCES)
	$(TYPE_PYTHON) -m ruff check --select F,UP022 python scripts tests tools examples

examples-test: shared | dev-env
	DOTMATCH_LIB=$(CURDIR)/libdotmatch.$(SHARED_EXT) PYTHONPATH=$(CURDIR)/python $(TYPE_PYTHON) -m pytest python/tests/test_examples_typed.py python/tests/test_doctests.py

compat39: shared
	DOTMATCH_LIB=$(CURDIR)/libdotmatch.$(SHARED_EXT) PYTHONPATH=$(CURDIR)/python PYTHON39=$(PYTHON39) bash scripts/check_python39.sh

scientific-tests: shared | dev-env
	DOTMATCH_LIB=$(CURDIR)/libdotmatch.$(SHARED_EXT) PYTHONPATH=$(CURDIR)/python $(TYPE_PYTHON) -m pytest -m scientific python/tests

mutation-scientific: shared | dev-env
	DOTMATCH_LIB=$(CURDIR)/libdotmatch.$(SHARED_EXT) PYTHONPATH=$(CURDIR)/python $(TYPE_PYTHON) scripts/check_mutation_sensitivity.py

quality: typecheck lint scientific-tests mutation-scientific python-test compat39

python-package-test:
	python3 scripts/check_python_wheel.py

workbench-ready:
	@if [ ! -d ../dotmatch-community ]; then \
		echo "dotmatch-community sibling checkout is required for workbench-ready" >&2; \
		exit 1; \
	fi
	npm --prefix ../dotmatch-community run lint
	npm --prefix ../dotmatch-community run test
	npm --prefix ../dotmatch-community run build
	@if command -v cargo >/dev/null 2>&1; then \
		cargo test --manifest-path ../dotmatch-community/src-tauri/Cargo.toml; \
	else \
		echo "cargo is required for Workbench Rust/Tauri tests" >&2; \
		exit 127; \
	fi

repository-ready:
	python3 scripts/check_repository_ready.py
	python3 scripts/check_agent_discovery.py
	$(MAKE) agent-tools-ready
	$(MAKE) agent-skill-ready
	$(MAKE) agent-reference-workflows-ready
	python3 scripts/check_scientific_readiness.py
	python3 scripts/check_workbench_surface.py
	python3 scripts/check_barcode_science_readiness.py
	python3 scripts/check_barcode_failure_fixtures.py
	python3 scripts/check_evidence_gallery.py
	python3 scripts/check_reviewer_readiness_assets.py
	$(MAKE) docs-ready

release-ready: scientific-tests mutation-scientific examples-test python-test python-package-test docs-ready scientific-readiness-ready assay-evidence-ready alphabet-policy-ready citation-metadata-ready native-comparator-scope-ready workflow-examples-ready evidence-gallery-ready distribution-record-ready bioconda-recipe-ready gpu-evidence-gate native-exact-gate hamming-seed-layout-gate guide-counter-gate public-crispr-evidence-gate crispr-comparison-gate barcode-comparison-gate feature-barcode-public-gate perturb-seq-public-gate perturb-seq-case-study-fixture-gate perturb-seq-case-study-public-gate amplicon-panel-public-gate bcl-tiny-public-gate oligo-adapter-public-gate reviewer-readiness-ready assaycode-readiness-ready agent-tools-ready agent-skill-ready agent-reference-workflows-ready
	python3 scripts/check_release_readiness.py

pretag-ready: examples-test
	$(MAKE) typecheck
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) cli-test
	$(MAKE) asan
	$(MAKE) python-test
	$(MAKE) python-package-test
	$(MAKE) repository-ready
	$(MAKE) release-ready
	$(MAKE) coverage
	npm run lint
	npm audit --audit-level=moderate
	npm run build
	NEXT_OUTPUT=export NEXT_PUBLIC_BASE_PATH=/dotmatch NEXT_PUBLIC_SITE_URL=https://dnncha.github.io/dotmatch npm run build

assay-evidence-ready:
	python3 scripts/check_assay_evidence.py

scientific-readiness-ready:
	python3 scripts/check_scientific_readiness.py

alphabet-policy-ready:
	python3 scripts/check_alphabet_policy.py

citation-metadata-ready:
	python3 scripts/check_citation_metadata.py

docs-ready:
	python3 -m sphinx -W -b html docs docs/_build/html

native-comparator-scope-ready:
	python3 scripts/check_native_comparator_scope.py

workflow-examples-ready:
	python3 scripts/check_workflow_examples.py

workflow-integration-test: dotmatch shared
	python3 scripts/run_workflow_integration_tests.py

workflow-adoption-status:
	python3 scripts/check_workflow_adoption.py

reviewer-readiness-ready:
	python3 scripts/check_reviewer_readiness_assets.py

agent-discovery-ready:
	python3 scripts/check_agent_discovery.py

.PHONY: agent-tools-ready agent-skill-ready agent-reference-workflows-ready
agent-tools-ready: dotmatch shared | dev-env
	python3 scripts/check_agent_tools.py
	PYTHONPATH=$(CURDIR)/python $(TYPE_PYTHON) -m pytest -q python/tests/test_agent_tools.py

agent-skill-ready:
	python3 scripts/check_agent_skill.py

agent-reference-workflows-ready:
	python3 scripts/check_agent_reference_workflows.py

distribution-record-ready:
	python3 scripts/check_distribution_record.py

.PHONY: assaycode-readiness-ready
assaycode-readiness-ready:
	python3 scripts/check_assaycode_readiness.py


bioconda-recipe-ready:
	python3 scripts/check_bioconda_recipe.py
	python3 scripts/check_assaycode_bioconda_recipe.py

distribution-channels:
	python3 scripts/check_distribution_channels.py

download-metrics:
	python3 scripts/check_download_metrics.py --output docs/download-metrics.json

joss-paper-ready:
	python3 scripts/check_joss_paper.py

repro repro-small:
	python3 scripts/repro_small.py

SAN_FLAGS = -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer
STRICT_WARNINGS = -Wall -Wextra -Wpedantic -Wformat=2 -Wconversion -Wno-sign-conversion -Wvla -Wimplicit-fallthrough -Wshadow -Werror
ASAN_DETECT_LEAKS := $(if $(filter Darwin,$(UNAME_S)),0,1)
ASAN_ENV = ASAN_OPTIONS=detect_leaks=$(ASAN_DETECT_LEAKS):abort_on_error=1 UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=1
ARCH_FLAGS = $(filter -mavx2,$(CFLAGS))
C_SOURCES = src/qda.c src/qdalign.c src/target_table.h include/qdalign.h include/qdmetal.h src/qdmetal_stub.c
FUZZ_SMOKE_ITERS ?= 3000
FUZZ_SMOKE_SEEDS ?= 80
FUZZ_LONG_ITERS ?= 400000
FUZZ_LONG_SEEDS ?= 6000

build/asan build/strict:
	mkdir -p $@

build/strict/ok: $(C_SOURCES) tests/test_qdalign.c tests/fuzz_fastq_cli.c tests/fuzz_qdalign_diff.c | build/strict
	$(CC) -O2 -std=c11 $(STRICT_WARNINGS) $(ARCH_FLAGS) -Iinclude $(DOTMATCH_VERSION_CFLAGS) -c src/qda.c -o build/strict/qda.o
	$(CC) -O2 -std=c11 $(STRICT_WARNINGS) $(ARCH_FLAGS) -Iinclude -c src/qdalign.c -o build/strict/qdalign.o
	$(CC) -O2 -std=c11 $(STRICT_WARNINGS) -Iinclude -c src/qdmetal_stub.c -o build/strict/qdmetal_stub.o
	$(CC) -O2 -std=gnu11 -Wall -Wextra -Werror $(ARCH_FLAGS) -Iinclude $(DOTMATCH_VERSION_CFLAGS) -c tests/fuzz_fastq_cli.c -o build/strict/fuzz_fastq_cli.o
	$(CC) -O2 -std=c11 -Wall -Wextra -Werror -Iinclude -c tests/fuzz_qdalign_diff.c -o build/strict/fuzz_qdalign_diff.o
	touch $@

strict: build/strict/ok

lint-c:
	python3 tools/lint_c.py

build/asan/dotmatch: $(C_SOURCES) | build/asan
	$(CC) $(SAN_FLAGS) -std=c11 -Wall -Wextra -Wpedantic $(ARCH_FLAGS) -Iinclude $(DOTMATCH_VERSION_CFLAGS) src/qda.c src/qdalign.c src/qdmetal_stub.c -o $@ $(ZLIB_LIBS) $(PTHREAD_LIBS)

build/asan/test_qdalign: tests/test_qdalign.c src/qdalign.c include/qdalign.h | build/asan
	$(CC) $(SAN_FLAGS) -std=c11 -Wall -Wextra -Wpedantic $(ARCH_FLAGS) -Iinclude tests/test_qdalign.c src/qdalign.c -o $@

build/asan/test_qdalign_threshold_alloc: tests/test_qdalign_threshold_alloc.c src/qdalign.c include/qdalign.h | build/asan
	$(CC) $(SAN_FLAGS) -std=c11 -Wall -Wextra -Wpedantic $(ARCH_FLAGS) -Iinclude tests/test_qdalign_threshold_alloc.c -o $@

build/asan/fuzz_fastq_cli: tests/fuzz_fastq_cli.c $(C_SOURCES) | build/asan
	$(CC) $(SAN_FLAGS) -std=gnu11 -Wall -Wextra $(ARCH_FLAGS) -Iinclude $(DOTMATCH_VERSION_CFLAGS) tests/fuzz_fastq_cli.c src/qdalign.c src/qdmetal_stub.c -o $@ $(ZLIB_LIBS) $(PTHREAD_LIBS)

build/asan/fuzz_qdalign_diff: tests/fuzz_qdalign_diff.c src/qdalign.c include/qdalign.h | build/asan
	$(CC) $(SAN_FLAGS) -std=c11 -Wall -Wextra $(ARCH_FLAGS) -Iinclude tests/fuzz_qdalign_diff.c src/qdalign.c -o $@

fuzz-smoke: build/asan/fuzz_fastq_cli build/asan/fuzz_qdalign_diff
	$(ASAN_ENV) ./build/asan/fuzz_qdalign_diff $(FUZZ_SMOKE_ITERS) $${FUZZ_SEED:-1}
	$(ASAN_ENV) ./build/asan/fuzz_fastq_cli $${FUZZ_SEED:-1} $(FUZZ_SMOKE_SEEDS)

fuzz-long: build/asan/fuzz_fastq_cli build/asan/fuzz_qdalign_diff
	$(ASAN_ENV) ./build/asan/fuzz_qdalign_diff $(FUZZ_LONG_ITERS) $${FUZZ_SEED:-$$(date +%s)}
	$(ASAN_ENV) ./build/asan/fuzz_fastq_cli $${FUZZ_SEED:-$$(date +%s)} $(FUZZ_LONG_SEEDS)

asan: build/asan/dotmatch build/asan/test_qdalign build/asan/test_qdalign_threshold_alloc
	$(ASAN_ENV) ./build/asan/test_qdalign
	$(ASAN_ENV) ./build/asan/test_qdalign_threshold_alloc
	$(ASAN_ENV) DOTMATCH_BIN="$(CURDIR)/build/asan/dotmatch" sh tests/test_cli_fastq.sh >/dev/null
	$(ASAN_ENV) PYTHONPATH=python DOTMATCH_BIN="$(CURDIR)/build/asan/dotmatch" python3 tests/test_native_fastq_validation.py
	$(ASAN_ENV) DOTMATCH_BIN="$(CURDIR)/build/asan/dotmatch" python3 tests/test_guide_counter_compatibility.py

netcheck:
	python3 tools/netcheck.py NET.md

inner: lint-c lint strict test fuzz-smoke

MUTATION_BASE ?= origin/main

mutation-c-changed:
	MUTATE_CFLAGS='$(ARCH_FLAGS)' python3 tools/mutate_c.py --changed-since $(MUTATION_BASE)

mutation-c:
	MUTATE_CFLAGS='$(ARCH_FLAGS)' python3 tools/mutate_c.py --report-only

LIBFUZZ_CC ?= $(firstword $(wildcard /opt/homebrew/opt/llvm/bin/clang /usr/local/opt/llvm/bin/clang) clang)
LIBFUZZ_SECONDS ?= 20

build/libfuzz:
	mkdir -p $@

libfuzz-fastq: | build/libfuzz
	if printf 'int LLVMFuzzerTestOneInput(const unsigned char *d, unsigned long n) { (void)d; (void)n; return 0; }\n' | $(LIBFUZZ_CC) -fsanitize=fuzzer -x c - -o build/libfuzz/probe 2>/dev/null; then \
		$(LIBFUZZ_CC) -O1 -g -fsanitize=fuzzer,address,undefined -std=gnu11 -Iinclude $(DOTMATCH_VERSION_CFLAGS) tests/libfuzz_fastq.c src/qdalign.c src/qdmetal_stub.c -o build/libfuzz/fastq $(ZLIB_LIBS) $(PTHREAD_LIBS); \
		mkdir -p build/libfuzz/corpus; \
		printf '\005@r1\nACGT\n+\nIIII\n@r2 x\nACGA\n+r2\nIIII\n' > build/libfuzz/corpus/seed; \
		ASAN_OPTIONS=detect_leaks=0:abort_on_error=1 ./build/libfuzz/fastq -close_fd_mask=2 -max_total_time=$(LIBFUZZ_SECONDS) -artifact_prefix=build/libfuzz/ build/libfuzz/corpus > build/libfuzz/run.log 2>&1 || { tail -40 build/libfuzz/run.log; echo "libfuzz-fastq: FAILED, crashing input in build/libfuzz/crash-*"; exit 1; }; \
		tail -1 build/libfuzz/run.log; \
	else \
		echo "libfuzz-fastq: SKIPPED, $(LIBFUZZ_CC) has no libFuzzer runtime (install Homebrew llvm or compiler-rt)"; \
	fi

gate: inner netcheck mutation-c-changed libfuzz-fastq cli-test asan typecheck python-test

web-audit:
	npm audit --audit-level=moderate

nightly: gate fuzz-long mutation-scientific mutation-c web-audit
	$(MAKE) libfuzz-fastq LIBFUZZ_SECONDS=900

hooks:
	git config core.hooksPath .githooks

dev-env: .venv/dev-env.stamp

.venv/dev-env.stamp: pyproject.toml tools/dev_requirements.py
	python3 -m venv .venv
	.venv/bin/python -m pip install -q --upgrade pip
	.venv/bin/python tools/dev_requirements.py > .venv/dev-requirements.txt
	.venv/bin/python -m pip install -q -r .venv/dev-requirements.txt
	touch $@

clean:
	rm -rf build dotmatch qda libdotmatch.a libdotmatch.so libdotmatch.dylib libqdalign.a libqdalign.so libqdalign.dylib
