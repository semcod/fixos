# ══════════════════════════════════════════════════════════
#  fixOS – Makefile
#  Użycie: make <cel>
# ══════════════════════════════════════════════════════════

.PHONY: help install install-dev test test-unit test-e2e test-real test-fast \
        test-unit-fast test-unit-par test-quick lint format clean build wheel-verify docker-build \
        docker-test docker-test-fedora docker-test-ubuntu docker-test-debian \
        docker-test-arch docker-test-alpine docker-test-all \
        config-init run-scan run-fix publish

GOAL ?= goal
BUILD_OUT ?= dist
PYTHON ?= $(shell if [ -x .venv/bin/python3 ]; then echo .venv/bin/python3; elif command -v python3 >/dev/null 2>&1; then command -v python3; else command -v python; fi)
WHEEL_VERIFY_OUT ?= build/wheel-verify
WHEEL_VERIFY_REPORT ?= $(WHEEL_VERIFY_OUT)/wheel-verify-report.json

# ── Domyślna komenda ──────────────────────────────────────
help:
	@echo ""
	@echo "  fixOS – dostępne komendy Makefile"
	@echo ""
	@echo "  Instalacja:"
	@echo "    make install        instaluj paczkę (runtime)"
	@echo "    make install-dev    instaluj z zależnościami dev"
	@echo ""
	@echo "  Testy:"
	@echo "    make test           wszystkie testy (unit + e2e mock)"
	@echo "    make test-fast      testy z paralelizacją (4x szybciej)"
	@echo "    make test-quick     szybkie testy bez docker/slow"
	@echo "    make test-unit      tylko unit testy"
	@echo "    make test-unit-par  unit testy z paralelizacją (4 procesy)"
	@echo "    make test-e2e       e2e testy z mock LLM"
	@echo "    make test-real      e2e testy z prawdziwym API (wymaga .env)"
	@echo "    make test-cov       testy + raport pokrycia"
	@echo ""
	@echo "  Jakość kodu:"
	@echo "    make lint           sprawdź kod (ruff)"
	@echo "    make format         sformatuj kod (black)"
	@echo ""
	@echo "  Docker:"
	@echo "    make docker-build        zbuduj wszystkie obrazy testowe"
	@echo "    make docker-test-fedora  testuj na Fedora"
	@echo "    make docker-test-ubuntu  testuj na Ubuntu"
	@echo "    make docker-test-debian  testuj na Debian"
	@echo "    make docker-test-arch    testuj na Arch Linux"
	@echo "    make docker-test-alpine  testuj na Alpine"
	@echo "    make docker-test-all     testuj na wszystkich systemach"
	@echo "    make docker-audio        testuj broken-audio w Docker"
	@echo "    make docker-thumb        testuj broken-thumbnails w Docker"
	@echo "    make docker-full         testuj broken-full w Docker"
	@echo "    make docker-e2e          uruchom e2e testy w Docker"
	@echo ""
	@echo "  Uruchomienie:"
	@echo "    make config-init    utwórz plik .env"
	@echo "    make run-scan       skanuj system (wszystkie moduły)"
	@echo "    make run-fix        uruchom sesję naprawczą (HITL)"
	@echo ""
	@echo "  Paczka:"
	@echo "    make build          zbuduj dystrybucję PyPI"
	@echo "    make wheel-verify   zbuduj wheel z HEAD i zweryfikuj jego zawartość"
	@echo "    make clean          usuń pliki tymczasowe"
	@echo ""

# ── Instalacja ────────────────────────────────────────────
install:
	pip install -e .

install-dev:
	pip install -e ".[dev]"
	@echo "✅ Zainstalowano z zależnościami dev"

# ── Testy ─────────────────────────────────────────────────
test: test-unit test-e2e

test-fast:
	@echo "⚡ Testy z paralelizacją (4 procesy)..."
	pytest tests/ -v --tb=short -n auto -m "not slow and not docker"

test-quick:
	@echo "⚡ Szybkie testy (bez slow/docker)..."
	pytest tests/unit tests/e2e/test_anonymization_layers.py tests/e2e/test_executor.py -v --tb=short -m "not slow and not docker"

test-unit:
	@echo "🧪 Unit testy..."
	pytest tests/unit/ -v --tb=short

test-unit-fast:
	@echo "🧪 Unit testy (paralelizacja - 4 procesy)..."
	pytest tests/unit/ -v --tb=short -n 4

test-unit-par:
	@echo "🧪 Unit testy (paralelizacja - auto, = CPU count)..."
	pytest tests/unit/ -v --tb=short -n auto

test-e2e:
	@echo "🧪 E2E testy (mock LLM)..."
	pytest tests/e2e/ -v --tb=short -k "not real_llm" -m "not slow and not docker"

test-real:
	@echo "🧪 E2E testy (prawdziwe API – wymaga .env)..."
	pytest tests/e2e/ -v --tb=short -k "real_llm"

test-cov:
	@echo "📊 Testy + raport pokrycia (z paralelizacją)..."
	pytest tests/ -v --tb=short --cov=fixos --cov-report=term-missing --cov-report=html:htmlcov -n auto -m "not slow"
	@echo "📊 Raport pokrycia: htmlcov/index.html"

# ── Jakość kodu ───────────────────────────────────────────
lint:
	ruff check fixos/ tests/ || true

format:
	black fixos/ tests/

# ── Docker ───────────────────────────────────────────────
docker-build:
	docker compose -f docker/docker-compose.yml build

docker-audio:
	docker compose -f docker/docker-compose.yml run --rm broken-audio

docker-thumb:
	docker compose -f docker/docker-compose.yml run --rm broken-thumbnails

docker-full:
	docker compose -f docker/docker-compose.yml run --rm broken-full

docker-e2e:
	docker compose -f docker/docker-compose.yml run --rm e2e-tests

# ── Multi-System Docker Tests ────────────────────────────
docker-test-fedora:
	@echo "🐧 Testing on Fedora..."
	docker compose -f docker/docker-compose.multi-system.yml run --rm test-fedora

docker-test-ubuntu:
	@echo "🐧 Testing on Ubuntu..."
	docker compose -f docker/docker-compose.multi-system.yml run --rm test-ubuntu

docker-test-debian:
	@echo "🐧 Testing on Debian..."
	docker compose -f docker/docker-compose.multi-system.yml run --rm test-debian

docker-test-arch:
	@echo "🐧 Testing on Arch Linux..."
	docker compose -f docker/docker-compose.multi-system.yml run --rm test-arch

docker-test-alpine:
	@echo "🐧 Testing on Alpine..."
	docker compose -f docker/docker-compose.multi-system.yml run --rm test-alpine

docker-test-all:
	@echo "🐧 Testing on all systems..."
	./docker/test-multi-system.sh

# ── Uruchomienie ──────────────────────────────────────────
config-init:
	fixos config init

run-scan:
	fixos scan

run-fix:
	fixos fix

# ── Paczka ───────────────────────────────────────────────
build:
	@echo "🔨 Budowanie paczki..."
	wellman run --root . --allow-primary-venv -- python -m build --outdir "$(BUILD_OUT)"
	@echo "✅ Paczka gotowa w $(BUILD_OUT)/"

# Zbuduj wheel z dokładnie bieżącej rewizji źródła i sprawdź jego zawartość.
# Katalog wyjściowy jest izolowany i należy do repozytorium. Starsze wheele
# w tym katalogu są jawnie wykrywane i usuwane przed budową.
wheel-verify:
	@set -eu; \
	OUT="$(WHEEL_VERIFY_OUT)"; \
	REPORT="$(WHEEL_VERIFY_REPORT)"; \
	REV="$$(git rev-parse HEAD)"; \
	echo "wheel-verify: source revision $$REV"; \
	DIRTY="$$(git status --porcelain --untracked-files=all -- fixos pyproject.toml setup.py MANIFEST.in VERSION)"; \
	if [ -n "$$DIRTY" ]; then \
		echo "wheel-verify: build inputs differ from source revision $$REV:" >&2; \
		printf '%s\n' "$$DIRTY" >&2; \
		exit 1; \
	fi; \
	mkdir -p "$$OUT"; \
	STALE="$$(find "$$OUT" -maxdepth 1 -type f -name '*.whl' | sort)"; \
	if [ -n "$$STALE" ]; then \
		echo "wheel-verify: excluding stale wheel artifact(s) from $$OUT:"; \
		printf '%s\n' "$$STALE"; \
		find "$$OUT" -maxdepth 1 -type f -name '*.whl' -delete; \
	fi; \
	rm -rf "$$OUT"; \
	mkdir -p "$$OUT"; \
	echo "wheel-verify: building wheel from $$REV into $$OUT"; \
	$(PYTHON) -m build --wheel --no-isolation --outdir "$$OUT" . >/dev/null; \
	WHEELS="$$(find "$$OUT" -maxdepth 1 -type f -name '*.whl' | sort)"; \
	COUNT="$$(printf '%s\n' "$$WHEELS" | grep -c . || true)"; \
	if [ "$$COUNT" -ne 1 ]; then \
		echo "wheel-verify: expected exactly one wheel in $$OUT, found $$COUNT" >&2; \
		exit 1; \
	fi; \
	WHEEL="$$WHEELS"; \
	echo "wheel-verify: verifying $$WHEEL"; \
	printf '%s\n' \
	  'import sys, zipfile, pathlib, json, re' \
	  '' \
	  'wheel = pathlib.Path(sys.argv[1])' \
	  'source = pathlib.Path(sys.argv[2])' \
	  'report = pathlib.Path(sys.argv[3])' \
	  'version_file = pathlib.Path(sys.argv[4])' \
	  'pyproject = pathlib.Path(sys.argv[5])' \
	  'source_rev = sys.argv[6]' \
	  'expected = version_file.read_text(encoding="utf-8").strip()' \
	  'text = pyproject.read_text(encoding="utf-8")' \
	  'match = re.search(r"(?m)^version\s*=\s*\"([^\"]+)\"", text)' \
	  'declared = match.group(1) if match else None' \
	  'with zipfile.ZipFile(wheel) as zf:' \
	  '    names = zf.namelist()' \
	  '    py_names = sorted(n for n in names if n.startswith("fixos/") and n.endswith(".py"))' \
	  '    payload = {n: zf.read(n) for n in py_names}' \
	  '    metadata_name = next((n for n in names if n.endswith(".dist-info/METADATA")), None)' \
	  '    metadata = zf.read(metadata_name).decode("utf-8") if metadata_name else ""' \
	  'meta_lines = metadata.splitlines()' \
	  'meta_name = next((line.split(":", 1)[1].strip() for line in meta_lines if line.startswith("Name:")), None)' \
	  'meta_version = next((line.split(":", 1)[1].strip() for line in meta_lines if line.startswith("Version:")), None)' \
	  'source_py = sorted(p.relative_to(source).as_posix() for p in (source / "fixos").rglob("*.py") if "__pycache__" not in p.parts)' \
	  'missing = sorted(set(source_py) - set(py_names))' \
	  'unexpected = sorted(set(py_names) - set(source_py))' \
	  'mismatched = sorted(n for n in set(source_py) & set(py_names) if (source / n).read_bytes() != payload[n])' \
	  'errors = []' \
	  'if meta_name != "fixos":' \
	  '    errors.append("metadata Name is %r, expected fixos" % (meta_name,))' \
	  'if meta_version != expected:' \
	  '    errors.append("metadata Version is %r, expected %r" % (meta_version, expected))' \
	  'if declared != expected:' \
	  '    errors.append("pyproject version is %r, expected %r" % (declared, expected))' \
	  'wheel_parts = wheel.name.split("-")' \
	  'wheel_version = wheel_parts[1] if len(wheel_parts) > 1 else None' \
	  'if wheel_version != expected:' \
	  '    errors.append("wheel filename version is %r, expected %r" % (wheel_version, expected))' \
	  'if missing:' \
	  '    errors.append("missing packaged Python files: %s" % (missing,))' \
	  'if unexpected:' \
	  '    errors.append("unexpected packaged Python files: %s" % (unexpected,))' \
	  'if mismatched:' \
	  '    errors.append("packaged Python files differ from source: %s" % (mismatched,))' \
	  'status = "FAIL" if errors else "PASS"' \
	  'report_data = {' \
	  '    "status": status,' \
	  '    "sourceRevision": source_rev,' \
	  '    "wheel": wheel.name,' \
	  '    "sourceVersion": expected,' \
	  '    "pyprojectVersion": declared,' \
	  '    "metadataName": meta_name,' \
	  '    "metadataVersion": meta_version,' \
	  '    "sourceFileCount": len(source_py),' \
	  '    "packagedFileCount": len(py_names),' \
	  '    "missingFiles": missing,' \
	  '    "unexpectedFiles": unexpected,' \
	  '    "contentMismatches": mismatched,' \
	  '    "errors": errors,' \
	  '}' \
	  'report.parent.mkdir(parents=True, exist_ok=True)' \
	  'report.write_text(json.dumps(report_data, indent=2) + "\n", encoding="utf-8")' \
	  'print("wheel-verify: %s wheel=%s version=%s files=%d/%d" % (status, wheel.name, meta_version, len(py_names), len(source_py)))' \
	  'if errors:' \
	  '    for item in errors:' \
	  '        print("wheel-verify: ERROR: " + item, file=sys.stderr)' \
	  '    sys.exit(1)' \
	  > "$$OUT/verify-wheel.py"; \
	$(PYTHON) "$$OUT/verify-wheel.py" "$$WHEEL" "." "$$REPORT" VERSION pyproject.toml "$$REV"; \
	echo "wheel-verify: PASS (report: $$REPORT)"

publish:
	$(GOAL) -a

clean:
	@echo "🧹 Czyszczenie cache i artefaktów..."
	rm -rf build/ dist/ *.egg-info/ .pytest_cache/ .coverage htmlcov/ __pycache__ .mypy_cache/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name ".DS_Store" -delete 2>/dev/null || true
	@echo "✅ Wyczyszczono"
