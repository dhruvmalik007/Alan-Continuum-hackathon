#!/usr/bin/env bash
# Pre-flight. Run at 09:00, not at 14:00.
#
# Every check below is something that cost time when it was discovered late: a
# phone that was never authorized, a Modal cold start mistaken for a hang, a
# Telegram bot whose webhook points at a host that no longer exists.
set -uo pipefail

ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
FAIL=0

echo "== toolchain =="
command -v node    >/dev/null && ok "node    $(node --version)"    || bad "node missing"
command -v python3 >/dev/null && ok "python  $(python3 --version 2>&1 | cut -d' ' -f2)" || bad "python3 missing"
command -v uv      >/dev/null && ok "uv      $(uv --version | cut -d' ' -f2)" || warn "uv missing (tests fall back to a venv)"
command -v adb     >/dev/null && ok "adb     $(adb version | head -1 | cut -d' ' -f5)" || bad "adb missing (Android platform-tools)"

echo
echo "== device =="
DEVICES=$(adb devices 2>/dev/null | tail -n +2 | grep -v '^$' || true)
if [ -z "$DEVICES" ]; then
  bad "NO DEVICE. Plug the handset in and authorize USB debugging."
  echo "     This is the one blocker with no fallback — fix it before anything else."
else
  echo "$DEVICES" | while read -r line; do
    state=$(echo "$line" | awk '{print $2}')
    if [ "$state" = "device" ]; then ok "$line"; else bad "$line (unauthorized — tap Allow on the phone)"; fi
  done
fi

echo
echo "== credentials =="
gh auth status >/dev/null 2>&1 \
  && ok "gh      $(gh api user -q .login 2>/dev/null)" \
  || warn "gh not authenticated (only needed to push)"

if command -v modal >/dev/null 2>&1 || python3 -c 'import modal' 2>/dev/null; then
  ok "modal   importable"
else
  warn "modal   not installed — 'uv run --with modal python -c \"import modal\"' fetches it"
fi

if [ -f .env ]; then
  grep -q '^TELEGRAM_BOT_TOKEN=..*' .env && ok "TELEGRAM_BOT_TOKEN set" || bad "TELEGRAM_BOT_TOKEN missing in .env"
  grep -q '^TELEGRAM_WEBHOOK_SECRET=..*' .env && ok "TELEGRAM_WEBHOOK_SECRET set" || warn "TELEGRAM_WEBHOOK_SECRET missing (webhook is then unsigned)"
else
  warn ".env absent — copy .env.example and fill it"
fi

echo
echo "== the gate (no dependencies, runs anywhere) =="
if python3 seed/safety/gate.py "je suis tombée cette nuit" 2>/dev/null | grep -q 'route    : urgent'; then
  ok "escalates a fall"
else
  bad "the gate did not escalate 'je suis tombée' — STOP and investigate"
fi
if python3 seed/safety/gate.py "je ne suis pas tombée" 2>/dev/null | grep -q 'route    : fast'; then
  ok "suppresses a negation"
else
  bad "negation regressed — a patient saying 'je ne suis pas tombée' would be told to call 15"
fi

echo
if [ "$FAIL" -eq 0 ]; then
  printf '\033[32mReady.\033[0m Read docs/BATTLE_PLAN.md and start at 09:30.\n'
else
  printf '\033[31mBlockers above.\033[0m Fix them before writing code.\n'
  exit 1
fi
