#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== typecheck =="
npm run typecheck

echo "== tests =="
npm test

echo "== expo-doctor =="
npm run doctor

echo "== android export =="
npm run export:android

echo "== web export =="
npm run export:web

echo "== Android source parity =="
npm run verify:parity

echo "ALL CHECKS PASSED"
