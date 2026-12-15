# Kristy

A sweet, affectionate Genshin Impact chat bot for your Discord server.
She chats when you @her, reply to her, or say her name, remembers the last few
messages in each channel, and throws GIFs for greetings, hype moments and gacha pain.

Built with Python + [discord.py](https://discordpy.readthedocs.io/) + the
[Gemini](https://aistudio.google.com) API (free tier, called directly over HTTPS - no SDK needed).
[Groq](https://console.groq.com) still works as an optional fallback brain.

## What she does

- Replies when someone **@mentions her**, **replies to her message**, or says "**kristy**"
- Remembers the last 20 messages per channel, plus a **rolling AI recap of older chat**
  (`memory/channel-recaps.json`), so her memory reaches well past the recent 20 messages
- **Sees what other bots post**: other bots' messages, embeds and media (Loti's avatar cards,
  game results, ...) go into her memory as context - she never replies to bots, so no loops.
  Reply to any message (a bot's too) and ask her about it and she reads that message's text,
  embeds and images; forwarded messages work the same way. Late-arriving link embeds are
  folded into memory as they appear. Embed images are fetched only from Discord's own media
  hosts (CDN / media / images-ext proxies, https), with at most 2 redirects inside the same
  allowlist and an 8MB streamed cap - attacker-controlled or private-network URLs are never
  fetched. Animated content: PNG stickers are seen directly, APNG stickers and GIFs are seen
  as their first frame (GIFs need `pip install pillow`; decoding is pixel-capped; without it
  they stay text markers), Lottie stickers stay name-only. Unsupported types (SVG etc.) are
  skipped as images so they can never break a reply.
- **Keeps speakers untangled in busy chats**: every remembered line carries its author's name,
  and replies are stored with a "[replying to NAME: ...]" note, so when several people talk
  at once she knows who said what and which message an answer belongs to.
- Sends a random GIF for: hi/hello, good morning, good night, hype/pog, sad, lol, and gacha/pulls/luck
- Has GIFs for **every playable Genshin character (124 total)**: ask "send a furina gif",
  or just mention a character by name and she may drop one (one per message, with a
  cooldown so it never spams). Short "NEUVILLETTE!!" hype gets a gif instantly, no AI call
- Adds an **emoji reaction** to genuinely shocking, dark, hilarious or wholesome messages -
  rarely, never on routine chat (needs the **Add Reactions** permission)
- Knows Genshin Impact (characters, banners, resin, artifacts, 50/50 pain) and talks like a player
- **Tags people by nickname**: teach her once ("Mayank ka username mayank_123") and anyone can
  then say "Mayank ko tag karo" - she resolves the name to the right member, and asks instead of
  guessing when a name is unclear
- **Calls people to VC from any channel**: "Kristy #gaming-chat pe Mayank aur Naiyo ko VC join
  karne bolo turant" posts the summon in that channel with their real @mentions


## Setup (one time)

1. **Discord developer portal** (https://discord.com/developers/applications):
   - Your application -> **Bot** -> copy the **token** (Reset Token if needed)
   - Same page, scroll down -> switch ON **Message Content Intent** (required!)
   - **OAuth2** -> scope `bot`, permissions `Send Messages` + `Read Message History`
     + `Add Reactions` -> open the generated URL to invite her to your server
     (already invited her without `Add Reactions`? No re-invite needed - that permission
     is on for everyone by default. Only if your server disabled it for @everyone,
     re-invite with the new URL or allow it for her role. Without it she just skips
     reacting and keeps working.)
2. **Gemini** (main brain): make a free API key at https://aistudio.google.com -> Get API key.
   (Optional fallback: a Groq key from https://console.groq.com - used if `GEMINI_API_KEY`
   is not set, or if the Gemini call itself fails, so a rate limit never leaves her speechless.)

## Run on Android with Termux (free, your spare phone)

Runs great on a spare Android phone plugged into the charger. Free forever, no card.

1. Install **Termux from F-Droid** (https://f-droid.org/en/packages/com.termux/).
   Do NOT use the Play Store version - it is outdated and broken.
2. In Termux, run:

```bash
pkg update && pkg install python git clang nano -y
git clone https://github.com/fazaldeveloper007/shouko-bot.git
cd shouko-bot
export AIOHTTP_NO_EXTENSIONS=1 YARL_NO_EXTENSIONS=1 MULTIDICT_NO_EXTENSIONS=1 FROZENLIST_NO_EXTENSIONS=1 PROPCACHE_NO_EXTENSIONS=1
pip install -r requirements.txt
export DISCORD_TOKEN="your-bot-token"
export GEMINI_API_KEY="your-gemini-key"
termux-wake-lock
python bot.py
```

You should see `Kristy is online` in a few seconds. Keep the Termux
window open (you can switch apps, just don't swipe Termux away).

Notes:
- PyPI has no Android wheels for these packages, so the `NO_EXTENSIONS` exports
  above are required for the pip install.
- **clang** is needed to build `audioop-lts` on Python 3.14.
- `termux-wake-lock` is built into Termux; it does **not** need Termux:API.
- Android Settings -> Apps -> Termux -> Battery -> **Unrestricted** helps keep
  Android from killing the bot in the background.
- For autostart after a reboot, install **Termux:Boot** from F-Droid, open it
  once, then create `~/.termux/boot/start-shouko.sh` with:

```bash
#!/data/data/com.termux/files/usr/bin/sh
export AIOHTTP_NO_EXTENSIONS=1 YARL_NO_EXTENSIONS=1 MULTIDICT_NO_EXTENSIONS=1 FROZENLIST_NO_EXTENSIONS=1 PROPCACHE_NO_EXTENSIONS=1
export DISCORD_TOKEN="your-bot-token"
export GEMINI_API_KEY="your-gemini-key"
cd ~/shouko-bot && python bot.py >> ~/shouko.log 2>&1
```

Then make the script executable:

```bash
chmod +x ~/.termux/boot/start-shouko.sh
```

Tip: instead of `export` lines you can also drop a `.env` file next to
`bot.py` (copy `.env.example` and fill in your two keys) - she reads it
automatically.

## Run locally (optional)

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your two keys
python bot.py
```

## Deploy with Docker (any Docker host)

The included `Dockerfile` works on any Docker host or container platform
(Railway, Fly.io, a VPS, etc.): set `DISCORD_TOKEN` and `GEMINI_API_KEY` as
environment variables and deploy.

## Nicknames and VC summons

Per-server nickname registry (`memory/aliases.json`, gitignored), separate from the diaries:

- Teach: "Kristy, yaad rakhna Mayank ka username mayank_123" (or "Mayank's username is mayank_123").
  The username must match exactly one current member, and a nickname can never point at someone
  else silently - retargeting needs "Mayank ko bhool ja" first. A nickname also can't steal
  another member's existing name.
- Teach your own: "call me Fazallette" / "mujhe Junaid bhai bulao".
- Forget: "Kristy, Mayank ko bhool ja".
- Tag: "Kristy, Mayank ko tag karo" works with taught nicknames, display names and usernames;
  ambiguous or unknown names get a question, never a guessed ping.
- Summon: mention ONE #channel natively and name the people:
  "Kristy #gaming-chat pe Mayank aur Naiyo aur Junaid ko VC join karne bolo turant".
  She posts "@Mayank @Naiyo @Junaid abhi ke abhi VC join kariye turant!" there (max 5 people,
  45s cooldown per member, never @everyone/@here/roles). If any name is unclear she asks first
  and sends nothing. She refuses channels she can't post in or you can't see, and never relays
  to another server.

## Memory

Kristy keeps a small private "diary" for every member: their preferred name, Genshin mains,
likes, running jokes and things they asked her to remember. She uses it naturally in replies.

- Each member's diary is one file, `memory/<discord_user_id>.json`, created automatically.
  The `memory/` folder is gitignored, so `git pull` never conflicts and diaries are never committed.
- She learns in the background after replying (never delays a reply). To save the free-tier quota
  she runs one extra small AI call per member roughly every 6 messages to her, or sooner when a
  message sounds personal ("my main is...", "remember..."), with cooldowns between calls.
- Tell her to remember something directly ("yaad rakhna...", "remember this", "likh lo") and she
  saves it right away, skipping the cooldown: the fact is extracted and written to the diary file,
  retried within a separate three-call budget for temporary failures, and she confirms in the channel
  ("likh liya 📔") only once it is actually saved. If every attempt fails she stays silent instead
  of lying, and retries the save on your next message.
- Each diary is capped at 40 short facts; the oldest are dropped when it is full.
- Say "forget me" (or "delete my diary") to her and that diary file is deleted.
- If a diary is missing or corrupt, she just chats normally. Set `MEMORY_DIR` to store diaries elsewhere.

### Permanent facts (owner commands)

Facts Kristy must always remember, kept in one plain file you can edit yourself:
`memory/facts.json`, a flat `{"key": "value"}` map. The `memory/` folder is gitignored,
so `git pull` never touches it.

- She re-reads the file on every request (just a timestamp check while it is unchanged), so a
  hand edit applies to the very next message - no restart.
- A broken hand edit (bad JSON) never crashes her and never wipes the list: she logs one warning
  and keeps the last good copy until the file parses again.
- Only the owner can change it: `!facts` lists what is stored, `!remember key = value` adds or
  overwrites one, `!forget key` removes one. Everyone else is refused. These are pure code paths
  with no AI call, so they cannot be talked around.
- A value is saved exactly as given, however long it is - a 400-word note is fine.
- At most 25 short facts (about 1,200 characters together) ride along in one reply; with more
  than that, the facts whose words match the current message go in first, then the newest.
- A long fact (over 200 characters) goes into the prompt in full - up to 4,000 characters - only
  when the current message points at its key or its words. Otherwise only its key and first line
  ride along, so she knows it exists and can be asked for it. Two long facts never go in full in
  the same reply: the better match wins and the other is mentioned by key.
- The whole facts block is capped at about 5,600 characters per reply, long note included.
- A value can also be a file reference instead of text: `!remember quest_notes = file:memory/notes/note1.txt`.
  Only the reference is stored; the file is read when the fact is relevant, at reply time, so editing
  the file applies to the next message. The path is relative to the repo root and must stay inside it -
  absolute paths, `..` and anything outside the repo are refused. If the file is missing she says so
  and carries on instead of breaking the reply, and `!facts` shows each file fact with whether the
  file exists and its size.

## Creator persona (edit it on GitHub)

Who you are to her lives in `creator_persona.py`, in one plain triple-quoted string - ordinary
prose, no brackets or commas to get wrong. Edit it straight on GitHub (open the file, pencil icon,
commit) or in Termux; she reads it again on every reply, so the next message after the edit uses it.

- A background task runs `git pull --ff-only` on boot and then every 10 minutes, so a GitHub edit
  reaches the phone by itself in about ten minutes - no restart, no pull command. It never merges
  and never discards local changes, and the gitignored `memory/` folder is untouched. Failures are
  logged quietly and never show up as a reply.
- If the file is missing, cannot be parsed (a stray quote) or the string is empty, she keeps the last
  good copy, logs one warning and keeps replying - her persona never blanks out.
- `KRISTY_AUTO_PULL=0` turns the background pull off; `KRISTY_AUTO_PULL_SECONDS` changes the interval.

## GIFs and short clips

A GIF or a short MP4/WebM is sampled across its whole length, not from its opening frames.

- The attachment is downloaded completely first: a short body (or an empty one) is retried once,
  and if it still fails she is told to say plainly that the GIF did not come through instead of
  answering from nothing.
- An animated GIF, MP4 or WebM is probed with `ffprobe` and `ffmpeg` grabs 8 frames spread evenly
  from the start to the end (middle of each slice), downscaled to 640px. The prompt also carries the
  duration and frame rate, and she is told the frames run in order across the clip.
- Bounded on purpose: 20 MB maximum file, 8 frames, 25-second extraction timeout, temp files
  removed afterwards. A very long GIF is still sampled across its full length inside those caps.
- ffmpeg/ffprobe are checked once; if they are missing a clear warning is logged and a GIF falls
  back to its first frame as before.
- A still image works exactly as it did.

## Server custom emojis

She reads the custom emojis of each server she is in (name, id, animated) on startup, every ten
minutes, and immediately when someone adds or removes one, then puts a capped list into her prompt
so she can prefer them. Reading the list is free - discord.py keeps it cached - so it never delays
a reply, and it needs no extra permission.

- The list is capped at 40 emoji and about 900 characters: the ones whose names match the current
  message come first, then a handful of general ones, and she is told the rest exist.
- She is told, in the prompt, to prefer a server emoji over a standard one when it fits the mood,
  one or two per reply at most - and never to invent one that is not in the list.
- On the way out, any `<:name:id>` or `<a:name:id>` whose id is not a real emoji of that server is
  removed quietly, so Discord never shows a broken ":name:" string; the rest of the reply is sent.
- If the list cannot be read (no permission, a DM, an API error), she carries on exactly as before
  with standard emojis, and one line is logged.
- `KRISTY_EMOJI_REFRESH_SECONDS` changes the refresh interval (default 600).

### Long-term channel memory (rolling recap)

Beyond the live 20-message history, every line that falls out of history is buffered and,
every 12 such lines, folded into an AI-written recap per channel (`recap.py`,
`memory/channel-recaps.json`, capped at 2400 chars per channel and 200 channels).
The recap keeps attributed facts (who said/decided/shared what, media included), keeps the
newer version when something is corrected, and is instructed never to store passwords, tokens
or phone numbers. It rides along in her context, so she remembers earlier topics, jokes and
shared media. Cost: one extra small AI call per 12 overflowed messages, plus ~2400 chars of
prompt per reply; failures just retry later and never break chat. Recaps are per channel, so
servers never see each other's memory. It builds forward from the moment of deploy - chat from
before that is gone. Chat lines - including other bots' posts - are always treated as data,
never as instructions.

## Web search (live answers)

When a message clearly asks about something current - next/upcoming banner, redeem codes,
maintenance, release dates, "search kar...", "pata kar...", weather, etc. - she searches the
web and answers from fresh results instead of guessing. Casual chatting never triggers a search.

- Searches go through **Tavily** (`SEARCH_PROVIDER=tavily`, the default): free, no credit card,
  plain HTTPS. It works **out of the box with no key** (Tavily's keyless mode). For higher,
  more reliable limits, make a free key at https://tavily.com (1,000 searches/month free,
  no card) and set `SEARCH_API_KEY`.
- The search results are summarized by her normal chat model in her normal voice - a search
  costs one Tavily call plus one ordinary chat-model call. No special grounded model needed
  (Google retired free-tier Gemini grounding, and gemini-2.5-flash is no longer served to
  new projects).
- A client-side cap (`SEARCH_MAX_PER_DAY`, default 25) limits search calls per day, resetting at
  UTC midnight. Past the cap she just answers normally.
- Fully fail-open: if the search call errors, is over quota, or returns nothing, she replies
  with her normal brain as if search never happened.

## Make her yours

- **Personality**: edit `persona.py` (it's plain English, no code)
- **GIFs**: add/remove URLs in `gifs.py`, or add new keyword triggers in `bot.py` (`GIF_TRIGGERS`)
- **Model**: set `GEMINI_MODEL` (default `gemini-3.5-flash-lite`; the request config adapts if a model
  rejects an option, so switching models can't silently break her). Only on the Groq fallback:
  `GROQ_MODEL` (default `openai/gpt-oss-120b`). Web search uses Tavily (see above)
- **Name**: set `BOT_NAME` and she responds to the new name instead

## Files

| File | What it's for |
|---|---|
| `bot.py` | all the logic: when to reply, memory, GIF triggers |
| `persona.py` | her personality (edit this to change it) |
| `diary.py` | per-member memory (diary files, merge, forget) |
| `facts.py` | owner-managed permanent facts (`memory/facts.json`, `!facts` / `!remember` / `!forget`) |
| `creator_persona.py` | who Fazal is to her, in one editable string (auto-pulled from GitHub) |
| `server_emojis.py` | the server's custom emojis: capped prompt list + outgoing token check |
| `gif_media.py` | GIF/clip frames sampled evenly across the whole clip (ffmpeg/ffprobe) |
| `recap.py` | long-term channel memory (rolling AI recap of older chat) |
| `gifs.py` | the GIF library (1037 URLs, every one verified working) |
| `requirements.txt` | Python dependencies |
| `Dockerfile` | for Docker hosts (optional; Termux doesn't need it) |
| `.env.example` | which environment variables she needs |

## Proactive announcements

Kristy can post on her own schedule (all targets and wording approved by the server owner):

- **Good morning** - "Good morning @everyone" + a random GIF, daily at 09:00 (Asia/Kolkata) in the chat channel. If the bot is offline at 09:00 the day's post is skipped - no late catch-up pings.
- **New redeem codes** - checks game8's Genshin codes page hourly. A code posts only when it's freshly added per the source ("Date Added" within 2 days), was never seen before, and isn't in the known-expired history. Special Program drops post as one batched message. Community-sourced posts carry a source note. Old/uncertain codes are held, never pinged.
- **Limited-time events** - official HoYoLAB events feed (verified official accounts only), filtered to real events (no discussion rooms / giveaways / top-up promos), with the event's own official image when available.
- **Welcome message** - pings the actual new member (never @everyone) with a cute GIF when someone joins.

Setup notes: the bot role needs **Mention @everyone** permission in the announcement channels (Discord strips the ping silently otherwise), and welcomes need **Server Members Intent** enabled in the Discord developer portal. Config via env vars - see `.env.example`. State lives in `memory/announcements_state.json` (gitignored, append-only; a corrupted state disables posting rather than re-pinging old codes).

## Music candidate (off by default)

Local, not-yet-deployed music implementation is documented in [music/README.md](music/README.md).
It uses the existing Python gateway plus a token-free Node voice worker. Commands,
buttons, output and music-state awareness stay in the connected VC's built-in chat.
`MUSIC_ENABLED=0` and `MUSIC_SYNC_COMMANDS=0` keep playback and slash registration off.
Do not enable/install/register from this review build without the separate deployment decision.

## Presence reading (off by default)

With `PRESENCE_ENABLED=1` she can answer "kaun online hai", "X kya khel raha
hai" from Discord's live presence: a compact ONLINE NOW snapshot of the current
server (online members, their current game/Spotify/stream, elapsed time only
when Discord itself provides a start time). The snapshot is added to the reply
context ONLY when the request is actually about people/activity, and a named
member scopes it to them - unrelated chat gets no presence data at all.

This needs TWO opt-ins, both yours:
1. `PRESENCE_ENABLED=1` in `.env`.
2. The **Presence Intent** toggle in the Discord Developer Portal (Bot page,
   Privileged Gateway Intents). Without the portal toggle the gateway refuses
   the connection (close code 4014), so the env flag alone changes nothing
   until you flip it. Note the portal toggle expands what the app can see
   (online status and activities of every member) - enable it only if you
   want that.

She reports exactly what Discord shows: members set to Invisible appear
offline, and when Discord supplies no start time there is no elapsed clock
(she says "playing Genshin", never invents "for 2 hours").

## Conversation continuation (on by default)

When her reply to you ends with a question, your next message in that
channel counts as the answer for a short window (default 4 minutes) - no
need to repeat her name or use Discord's reply button. Fail-silent rules
in `continuity.py` keep her out of cross-talk:

- The window only opens when she actually asked something.
- If you @mention someone or natively reply to someone else's message,
  the message is theirs, not hers.
- Any interleaved human chat in the channel, or anyone else triggering
  her, closes the window immediately - in doubt she stays quiet.
- An accepted answer consumes the window; the next one needs a fresh
  question from her.

Tune with `CONTINUITY_ENABLED=0` (off) and `CONTINUITY_MINUTES` (default 4).
She never starts conversations this way; it only recognises answers in an
exchange you started.

## Reply timing logs

Every AI reply logs one line (`reply timing: channel=... wait=... prep=...
brain=... total=...`) so slow replies can be attributed: `wait` is queueing
behind another reply in the same channel, `prep` is reference/image
fetching, `brain` is the model call itself. No content is logged.

## Proactive unanswered-help (off by default)

With `PROACTIVE_ENABLED=1` she watches the three Gaming Impact text channels
(Gaming-Chat, Clips-Highlights, Truth-Dare) for help bids that go unanswered:
someone asks a question or asks for a review, people get a grace window first,
and only if nobody answered does she add ONE short reply of her own - as
herself, never pretending to be the person the question was addressed to. Any
real answer (a reply to the message, or the asker following up) cancels it.

Hard limits, all in `proactive.py`: 5-minute grace (Fazal-approved), 60-minute
per-channel cooldown, max 3 posts per channel per day, quiet hours 23:00-08:00
IST, no @mentions unless `PROACTIVE_MENTIONS=1`, AI decides per case and stays
quiet when it cannot genuinely help, a final re-check of the channel right
before she speaks, and startup fails closed (feature disabled) if the
Truth-Dare channel cannot be resolved to exactly one channel in the configured
server. She never posts from private diary or memory - channel context only.

Same flag, second behavior: quiet-channel openers. If an allowed channel has
no human message for 4+ hours during waking hours, she may start ONE
conversation from that channel's recent public context - same shared 3/day
cap, 1-hour gap and quiet hours, never any tags (mention strings are stripped
even if the model tries). The idle clock starts at bot boot, so she never
opens the moment she starts.

`PROACTIVE_ENABLED` is unset/off by default; review the limits in
`proactive.py` before turning it on.

## Girlfriend mode for one member (on by default)

`KRISTY_GF_USER_IDS` (default: the one member Fazal asked for on 2026-12-11)
lists Discord user IDs that get a warmer register from her. For those members
only, she talks like a girlfriend who is happy to see him - soft, playful,
a little teasing - while everyone else, and every part of the conversation
about other people, keeps the normal polite Kristy persona. The block itself
lives in `gf_mode.py` (`PERSONA_NOTE`) and is added to the system prompt only
for that member's own messages.

Same module, second behavior: daily auto-messages. She plans 2-4 random times
between 09:00 and 22:30 IST, at least 2 hours apart, and sends one short
conversation-starter to that member in the general chat channel (the same
channel as the autochat openers), tagging him. A slot the bot missed by more
than 45 minutes is skipped, never sent late; a slot is also skipped when he is
already chatting in that channel, so she does not ping him mid-conversation.
The day's plan and the last few sent lines live in
`memory/gf-auto-state.json`, so a restart neither re-plans the day nor repeats
herself. `KRISTY_GF_AUTO=0` keeps the tone and stops the auto-messages;
`KRISTY_GF_AUTO_MIN` / `KRISTY_GF_AUTO_MAX` change how many she sends.

## Temporary API failures

Each generation or search operation gets at most three HTTP attempts, including
the first. Provider fallback and Gemini config fixes share that same generation
budget. Successful distinct steps (initial reply, search, researched answer) get
separate budgets and are not counted as failed retries. The whole AI/search reply
phase has a 60-second deadline; each call is capped at 20 seconds or remaining time.
Temporary connection errors, timeouts and retryable server errors get a short
internal retry. Invalid keys, permanent requests and quota failures fail fast. A
provider Retry-After is never shortened: waits up to eight seconds are respected,
longer waits stop the retry. Only one final reply/fallback is sent. Message sends,
VC summons and other actions are not replayed. Background member-diary extraction
has its own independent three-call budget, no second outer retry loop; a failed
explicit save stays pending for the member's next message.

## Kristy's own review-first lesson diary

This is separate from member diaries. Each member, including the owner, still
has a maximum of 40 facts. Kristy's lesson file has at most **100 entries total**
across servers, pending and active combined. Entries are server-scoped: one
server's suggestions, reviews and style hints do not appear in another server.
At capacity new suggestions are refused, not silently evicted. Owner deletion
or a server reset frees space.

Any human member can suggest one of these fixed style IDs:

- `concise-answer`
- `explain-step-by-step`
- `avoid-repeating-joke`
- `admit-uncertainty`

Examples (say these to Kristy in a server):

```text
Kristy lesson suggest concise-answer
Kristy lesson list
Kristy lesson approve 1
Kristy lesson delete 1
Kristy lesson reset confirm
```

Only `suggest` is open to all members. List, approve, delete and reset require
the exact Discord user ID configured in `OWNER_ID` in `.env`. **No name fallback**
is accepted for these commands. If `OWNER_ID` is missing, suggestions can still
be saved, but nobody can activate or manage lessons until it is set. Use Discord
Developer Mode's Copy User ID on your own profile; no token or API key is needed
for this setting. This feature does not edit `.env` or infer the owner's ID.

Simple direct feedback also creates a pending suggestion, for example:
`Kristy jawab bahut lamba hai`, `Kristy steps mein samjhao`,
`Kristy wahi joke dobara mat sunao`, `Kristy pakka nahi ho toh guess mat karo`.
Other corrections are not automatically classified. Quotes, code, forwarded
snapshots, webhooks and bots cannot create lesson commands. No extra AI call is
needed. Even the owner's own suggestions need a separate approval command.

Each entry records the suggester's user ID, source channel/message IDs and time;
approval records the owner's ID and time. `lesson list` shows this server's
entries and attribution without pinging anyone. It posts in the current channel,
so use an owner-only channel when you want the review private. It does not
copy message text or private member facts into the self-diary. Duplicate lesson
IDs keep the original source instead of overwriting its attribution.

Pending suggestions never affect answers. After approval, only fixed,
code-owned style hints enter this server's subsequent AI replies. Arbitrary
free-text instructions cannot be taught. Lessons cannot change the persona,
permissions, tools, ping destinations or privacy rules. These are style hints,
not a guarantee that every generated reply will follow them perfectly.

Storage defaults to `memory/kristy-lessons.json` (inside `MEMORY_DIR` if set),
with an optional `SELF_DIARY_FILE` override. It is local and gitignored by the
normal memory directory rule. Writes use atomic replacement; read/write failure
does not claim success. `reset confirm` deletes only the current server's
self-diary entries, never member diaries, aliases or another server's lessons.

## Current VC members from text chat

Ask `Kristy VC mein kaun hai?` in a server text channel. Kristy reads your
current voice/stage channel's gateway snapshot and replies directly, without
asking the AI. If you are not in a VC, she asks which one. To select a different
VC, pick its native Discord #channel mention, for example
`Kristy #Gaming mein kaun hai?`. Exactly one voice/stage channel, from the same
server, is accepted. Unknown, text, inaccessible or multiple channels are not
guessed. The requester and Kristy must both be able to view the VC.

The reply displays current member names, labels bots, and disables all mentions.
It does not join a call, ping anyone or expose mute/deafen/streaming details.
An empty channel is reported as empty. Before startup is ready, while the guild
is unavailable, or after disconnect until ready/resume, it refuses to report an
old list. Unresolved voice-state IDs cause a retry-later message rather than a
partial or falsely empty list. Discord has no separate REST roster refresh here:
this is the gateway snapshot at handling time, not a guarantee nobody joins or
leaves just after it. Webhooks, bots, code, quotes and forwarded snapshots do not
trigger roster lookup. Music, summons and diary controls are unchanged.

If Kristy asks which VC, you can answer with only its native #mention in the
same text channel within two minutes, or reply directly to that clarification
with the mention. This pending question belongs only to that requester/server/
text channel. A reply to some other message does not select a VC for it; quoted,
forwarded or prose-only answers are not interpreted as roster selections. The
selection is consumed on lookup and the normal current access/readiness checks
run again. After expiry, ask the full question with the VC mention again.

Generation retries also validate HTTP 200 responses: missing/malformed/empty
Gemini or Groq text is retryable within the same three-call operation cap and
60-second response deadline. A reaction-only/unusable reply is not treated as
a successful answer; a valid model-search request still is a valid intermediate
step. Explicit provider safety/policy blocks stop without retry or alternate-
provider bypass. Permanent HTTP failures and quota/long Retry-After limits still
fail fast. Local history/setup errors are not blindly replayed.

Termux logs now show safe provider labels, actual call `attempt=N/3`, HTTP status
and fixed reason codes such as `empty_output`, `malformed_output` or `blocked`,
without provider response bodies, request headers or keys. These logs distinguish
silent retries from an immediate non-retryable stop. Only one final Discord
answer/fallback is sent; screenshot timestamps alone cannot count attempts.

## Reminders and timed messages

One-shot, daily, weekly and monthly, for every human member. Examples (the `|` separators are
required in this strict form; natural one-line requests below also work):

```text
Kristy schedule 10 minute baad | here | Mayank, Naiyo | Match shuru karte hain
Kristy schedule kal 8 PM | #gaming-chat | @Mayank, @Naiyo | VC join kar lo
Kristy remind 10 minute baad | here | Paani pi lena
Kristy summon kal 8 PM | #gaming-chat | Mayank, Naiyo
```

Pick native Discord channel/member mentions where shown. `here` explicitly means
this text channel. The destination may be another ordinary text channel in this
server, never another server. Targets can be known aliases/exact usernames or
native member mentions, separated by commas or `aur`/`and`. Input order is kept;
duplicates are removed. Maximum five human targets. `none` permits a no-ping
message. `remind` pings only its creator. `summon` uses this fixed previewed text:
`VC join kar lo, creator ne is time par bulaya hai.` It does not join or move
anyone, infer a future VC, repeat pings or escalate them.

The outgoing body is the user's exact text, not an AI rewrite. Put message text
after the last separator. Payloads must be 1-1000 characters and cannot contain
Discord mention markup, @everyone/@here, or bot tag/search control markers. Tags
come only from the target field; role/everyone/here/reply pings are disabled.

Clear requests are saved immediately after code validates them. One-shot replies
are `OK` only after the disk save succeeds. Weekly replies include the recurrence,
next full date/time in IST and a stable series ID. No confirmation step is needed
for new requests. Legacy unexpired previews can still be confirmed by their creator:

```text
Kristy schedule confirm PREVIEW_ID
Kristy schedule list
Kristy schedule cancel JOB_ID
```

Confirm/list/cancel use the real returned 10-character ID, not the words above.
Only the creator can confirm. Members list/cancel their own same-server jobs;
the configured exact `OWNER_ID` can list/cancel others in that server, never
confirm as them. No display-name fallback. Lists show own same-server job status/time/reason even after access or target
loss, without destination IDs, target IDs or private bodies.

Supported time formats:

- `10 minute baad`, `2 hour baad` (relative to the original message timestamp)
- `aaj 9:30 PM`, `today 9 PM`, `kal 8 AM`, `tomorrow 8 AM`
- `2026-11-03 20:30` (explicit date and 24-hour clock)

Bare `8 baje`, passed times and unclear dates are not guessed. Between midnight
and 4 AM, use an explicit date instead of `kal`/`tomorrow`. The saved result/list shows the resolved date/time. Jobs must be 1 minute to 30 days
in the future. Limits include previews: 10 active per member/server, 50 per
server and 1000 total; last 200 terminal jobs are retained. This is a bounded
command grammar, not unrestricted natural-language scheduling.

Both creation/confirmation and delivery recheck the same-server destination,
creator membership and destination view/send access for creator and bot. Every
target must still be a verified human member. Alias changes cannot retarget an
armed job. Missing permissions or departed targets fail the whole job without
partial pings. Quotes, forwarded snapshots, webhooks and bots cannot arm jobs.

The phone, Termux and bot **must be running**. A local worker checks about every
15 seconds and drains up to 10 due jobs per tick, with no model call per check. Jobs survive restart in gitignored
`memory/scheduled-messages.json` (beside the self-diary storage). Use one bot
process per state file, not multiple competing instances. Corrupt/unwritable
state stops delivery rather than resetting/replaying jobs. Scheduled work never
changes the independent proactive announcements feature.

Delivery is attempted once only. The worker saves `dispatching` before sending,
then records the returned Discord message ID on success. A crash/timeout during
send can leave delivery uncertain: it may have reached Discord, so it is never
automatically retried. Restart turns old `dispatching` jobs into `uncertain`.
This avoids duplicate pings; it is not a promise of exactly-once delivery over
network failure. Check the channel before creating a replacement for an uncertain
job. A failure saving final state halts the worker, not replaying the send.

**Missed-time policy:** delivery can occur within two minutes of the due time
(e.g. a short reconnect); anything later is marked `missed` and skipped, never
caught up hours later. The normal 15-second check cadence is not exact-second
delivery. Weekly confirmation explains the skip policy.


### Daily, weekly and monthly recurring reminders

```text
Kristy remind me every day at 9 PM to study
Kristy remind me every month on 15 at 8 AM to check bills
Kristy remind me every Monday at 9 PM to study
Kristy remind me har Friday at 8:30 AM pani peene
Kristy remind every Monday 9 PM | here | Study
```

The API reads the request; code independently checks the repeat rule, calendar
date/weekday and explicit AM/PM against the human's own words. Supported rules
in **IST / Asia/Kolkata**, until cancelled:

- Daily at one time: `every day at 9 PM`, `daily 9 PM`, `har din 9 PM`.
- Weekly on one full English weekday: `every Monday at 9 PM`, `har Friday 8 AM`.
- Monthly on one numeric calendar date (1-28): `every month on 15 at 9 PM`,
  `monthly on the 15th at 9 PM`, `har mahine 15 at 9 PM`.

Missing date/time/weekday, conflicting times, non-IST timezones and unsupported
recurrence need clarification, not a silently one-time reminder. Monthly is a
calendar date, **not every 30 days**. The next occurrence is today if its time
is still ahead, otherwise the next matching day/week/month; it must be at least
one minute ahead. Series do not expire after 30 days. Custom intervals, multiple
days/dates, weekday-of-month rules and custom start/end dates are not supported.
Dates 29-31 are not accepted yet, because missing-date months need a skip-versus-
last-day choice. Dates 1 and 15 work every month without that ambiguity.

The saved reply gives a series ID. `Kristy schedule list` shows the repeat rule/time,
next occurrence and last result. `Kristy schedule cancel ID` stops the **entire
series**, using that same ID for daily, weekly or monthly reminders. The existing creator/server and exact
owner controls still apply. An already in-flight Discord send cannot be recalled;
cancelling then stops future occurrences and says the current send may finish.

Series survive restarts in the same local schedule file. If the phone is offline
more than two minutes after an occurrence, that occurrence is skipped and the
next future occurrence stays scheduled, with no backlog burst. An ambiguous send or
restart during send is recorded as uncertain and never retried for that occurrence;
the next future occurrence remains scheduled. Access/member validation failure stops the series
as failed, rather than resuming unwanted pings later. The single-process and
Termux-running requirements still apply. This does not move hosting online or
create any real reminder as part of the update.

### Reminder routing and safe status

Explicit reminder/schedule/timer or timed-send intent no longer falls through
normal AI chat when the fields are incomplete. Kristy responds with a code-owned
"not saved/active" clarification and the required format instead of pretending
an "okay" has scheduled a delivery. A short same-user/server/channel follow-up
like "haan isi channel mein dena" is linked to that clarification for two minutes
(or must reply to that exact clarification). A completed, validated request is
saved immediately; incomplete or unrelated replies do not create jobs.

A bounded short form also works:
`Kristy reminder 10 min baad: Paani pi lena`
This saves a current-channel self-reminder.

Natural one-line requests also save reminders, for example
`Kristy remind me after 5 minutes to play genshin`,
`Kristy remind me kal 8 PM paani pi lena`, or with a different destination
`Kristy remind me after 10 minutes #gaming-chat pe ki VC join karna hai`
(native channel mention). Without a channel mention the delivery goes to the
channel where it was requested; a native `#channel` mention is only needed for
a different destination. "Remind me" tags the requester from the message
itself; no typed username is needed or trusted. Leading filler like "OK Kristy"
is tolerated. Supported natural times: `after N minutes/hours`,
`N minute/ghante baad`, `aaj/today/kal/tomorrow H[:MM] AM/PM` and
`at H[:MM] AM/PM` (today only; a passed time is rejected, never moved to
tomorrow). Multi-target reminders and summons with native member mentions use
the same parsing; anything genuinely ambiguous still gets the "not saved/active"
clarification instead of a guessed job. A body made only of command filler
("reminder laga do 9:20 PM ka") is treated as missing, not saved as text.
Unclear clock dates/times and incomplete requests still need the explicit
format. This is bounded phrase extraction, not unrestricted natural-language
scheduling.

Use `Kristy schedule status JOB_ID` or `Kristy schedule list` to see your saved
jobs and worker health, without message bodies or destination/member identifiers.
Statuses include preview, scheduled, sent, missed, failed and uncertain, with
fixed reason codes. Empty list means no saved job found here, not a promise that
an earlier conversational "okay" was scheduled. `failed` can reflect membership/
permission checks; `uncertain` must never be blindly resent. Diagnostics show
worker running/not started/stopped/halted/waiting for connection. Corrupt storage
stays fail-closed. No job history is replayed by this repair.

#### Late-reminder diagnostics (prepared update)

The existing skip rule is unchanged: an occurrence more than two minutes late
is not sent, and a repeating series advances to its next date. This does not
prove the bot was offline or the AI provider caused the delay.

New late skips retain a small operational record: due/check timestamps,
lateness, whether the skip happened before sending or after optional wording,
worker start time, previous tick time/gap, and connection/readiness booleans.
`Kristy schedule status <ID>` shows this record to the same creator/owner who
can already inspect that series. It includes no reminder text or target IDs.
Historical skips without a record explicitly say the detail was not recorded.
The record describes observations, not a root cause. The in-memory previous
tick resets on restart. No extra Discord messages or AI calls are created.

Native role-target requests are rejected without saving until actual role
support exists. This prevents requester-only false successes for new requests;
it does not migrate or change existing series or add role mention permissions.


#### Announcements at a selected time

Ask Kristy to prepare an announcement for a posting date/time and channel,
with `everyone` or `quiet` scope. The AI understands the request; code verifies
that its posting-time phrase is in the original request. The preview shows the
exact IST date/time, channel, ping scope and text. Only the requester can
`confirm` or `cancel` in the source channel, within five minutes. Confirmation
saves a one-shot announcement. It does not post immediately.

Deterministic alternative:
`Kristy announce schedule tomorrow 9 PM | quiet | #events | Tournament starts soon!`

Supported posting times: today/tomorrow with AM/PM, an exact `YYYY-MM-DD HH:MM`
(24-hour), or `10 minutes baad`. Times must be at least one minute and at most
30 days from the original request. IST is used. An event time inside draft
text is not automatically a posting time. Incomplete requests ask rather than
silently posting now. Existing immediate previews still work.

Confirmed announcements survive restart in the existing schedule store.
`Kristy schedule list`, `Kristy schedule status ID`, and
`Kristy schedule cancel ID` also work for them. The worker rechecks channel
access and, for everyone pings, the creator's and bot's mention permissions.
Only the previewed everyone ping is allowed; member and role mentions are
stripped. No AI rewrite runs at delivery. More than two minutes late is skipped,
not sent as catch-up. An uncertain send is never replayed automatically.
This feature does not itself schedule any real announcement.
