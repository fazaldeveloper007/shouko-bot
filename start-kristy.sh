#!/data/data/com.termux/files/usr/bin/bash
# Kristy - normal production start (Gaming Impact server).
#
# Usage:
#   cd ~/shouko-bot
#   ./start-kristy.sh        (first time only: chmod +x start-kristy.sh)
#
# API keys and secrets are NOT in this file. Export them in the shell
# before starting, exactly like before (e.g. the Gemini key). This
# script only sets feature flags, clears test-mode variables, and
# starts the bot in the foreground.

set -euo pipefail
cd "$(dirname "$0")"

# Safety: never run two copies at the same time.
if pgrep -f "python bot.py" >/dev/null 2>&1; then
  echo "bot.py pehle se chal raha hai. Pehle usko band karo (Ctrl+C), phir dobara start karo."
  exit 1
fi

# Trial/test variables must never leak into a production start.
unset KRISTY_ONLY_GUILD_ID ANNOUNCE_ENABLED

# Production flags (verified launch settings, unchanged).
export MUSIC_ENABLED=1
export KRISTY_LIVE_ENABLED=1
export KRISTY_LIVE_PRIVATE_CONFIG="$HOME/.config/kristy/live.json"
# His real creator persona text lives on the phone, not in the repo (history was
# scrubbed). Fail-open: his file wins when it exists, and the block is empty when not.
export CREATOR_PERSONA_FILE="${CREATOR_PERSONA_FILE:-$HOME/.config/kristy/creator_persona.py}"
export KRISTY_LIVE_NOTICE_APPROVED=1
export KRISTY_LIVE_CONFIRMED_FREE_TIER=1
export MUSIC_SYNC_COMMANDS=0
export MUSIC_TEST_GUILD_ID=
export BIRTHDAY_ENABLED=1
export PROACTIVE_ENABLED=1
export PROACTIVE_GRACE_MINUTES=1
export ANNOUNCE_FORCE_CODES=THEWORLDSHELOVES,CRYOARCHONAFS,THEHEADMAID
export OWNER_ID=1217032327260274773

# Girlfriend mode (Fazal, 2026-12-11): only this one member gets the warmer
# register from her, and she starts 2-4 casual chats a day with him in the
# general chat (same channel as the autochat openers). Set KRISTY_GF_AUTO=0
# to keep the tone but stop the auto-messages.
export KRISTY_GF_USER_IDS=1379369873334993057
export KRISTY_GF_AUTO=1

exec python bot.py
