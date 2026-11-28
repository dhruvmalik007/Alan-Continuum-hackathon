# Everything runs through `uv`, so tomorrow there is no venv to create and no
# install step to fail. `uv run --with X` resolves on demand and caches.
#
# Verified on 2026-11-27: the host has no pytest in any system Python, and `uv`
# is at ~/.local/bin/uv. That is exactly why this file does not call `python3 -m
# pytest` directly.

UV ?= uv
PY := $(UV) run --quiet --with pytest python

.PHONY: help check seed test test-safety test-auth test-kotlin demo agent dashboard clean

help:            ## Show this help
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

check:           ## Verify the toolchain is present (run this at 09:00, not 14:00)
	@echo "== toolchain =="
	@command -v node    >/dev/null && echo "  node    $$(node --version)"    || echo "  node    MISSING"
	@command -v python3 >/dev/null && echo "  python  $$(python3 --version 2>&1 | cut -d' ' -f2)" || echo "  python  MISSING"
	@command -v $(UV)   >/dev/null && echo "  uv      $$($(UV) --version | cut -d' ' -f2)" || echo "  uv      MISSING"
	@command -v adb     >/dev/null && echo "  adb     $$(adb version | head -1 | cut -d' ' -f5)" || echo "  adb     MISSING"
	@echo "== devices =="
	@adb devices | tail -n +2 | grep -v '^$$' || echo "  NO DEVICE ATTACHED — fix this before writing code"
	@echo "== credentials =="
	@gh auth status >/dev/null 2>&1 && echo "  gh      $$(gh api user -q .login)" || echo "  gh      NOT AUTHENTICATED"
	@$(UV) run --quiet --with modal python -c 'import modal' 2>/dev/null && echo "  modal   importable" || echo "  modal   not installed (uv will fetch it)"

seed:            ## Copy the seed modules into a fresh app skeleton
	@echo "Seed modules live in seed/. Copy them, do not rewrite them:"
	@echo "  seed/safety/     the deterministic gate  (282 lines of rules + 34 dispatch)"
	@echo "  seed/protocols/  ALD/PRADO as data       (no slot time in code)"
	@echo "  seed/privacy/    redaction + egress gate (Kotlin, shared fixture)"
	@echo "  seed/thread/     symptom memory + schedule (Kotlin)"
	@echo
	@echo "Read docs/BATTLE_PLAN.md for where each one goes."

test: test-safety   ## Fast tests only. Kotlin needs Android Studio / gradle. ##
	@echo
	@echo "Kotlin: run 'make test-kotlin' if moshi-lite/android is present."

test-safety:     ## The deterministic gate: 39 tests, no dependencies
	@cd seed/safety && $(PY) -m pytest test_rules.py -q -p no:cacheprovider

test-auth:       ## continuum-auth-service: pytest + ruff
	@cd continuum-auth-service && $(UV) run --python 3.12 --with-requirements requirements-dev.txt pytest -q
	@cd continuum-auth-service && $(UV) run --python 3.12 --with-requirements requirements-dev.txt ruff check .
	@cd continuum-auth-service && $(UV) run --python 3.12 --with-requirements requirements-dev.txt ruff format --check .

test-kotlin:     ## Redactor parity, threads, schedule (needs the android tree)
	@if [ -d moshi-lite/android ]; then \
		cd moshi-lite/android && ./gradlew :app:testDebugUnitTest; \
	else \
		echo "moshi-lite/android not present — skipped"; \
	fi

demo:            ## The gate, on stage, with no app running
	@echo "== the safest demo in the deck =="
	@cd seed/safety && python3 gate.py "je suis tombée cette nuit et j'ai très mal à la hanche"
	@echo
	@cd seed/safety && python3 gate.py "je ne suis pas tombée"
	@echo
	@cd seed/safety && python3 gate.py "je peux prendre de l'ibuprofène ?"

agent:           ## Deploy the turn endpoint to Modal
	@$(UV) run --with modal modal deploy deploy/agent/app.py

dashboard:       ## Anything with a public URL, printed so you can find it
	@echo "Use yesterday's dashboard: http://34.155.198.166"
	@echo "(docs/DEMO.md has the screenshot if it is down.)"

clean:
	@find . -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
	@find . -name '.pytest_cache' -type d -prune -exec rm -rf {} + 2>/dev/null || true
	@echo "cleaned"
