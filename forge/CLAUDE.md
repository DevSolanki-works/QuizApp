# CLAUDE.md — Forge: AI Trivia Showdown

> **Context Routine:** Paste this file at the start of every new conversation so Claude has full context.
> **Maintenance Protocol:** Claude updates this file after every major milestone and provides the new version as a complete copyable block.

---

## 🧠 Who I Am

- **Status:** 2nd-year CS AI/ML student (Strong Python background, currently learning full-stack).
- **Current Phase:** LIVE on Google Play Store. **iOS build submitted to Apple App Store for review** (August 2026) — TestFlight-tested, Google Sign-In/gameplay/ads all confirmed working on a real device beforehand. Core app + monetization is technically stable after a genuinely rough stabilization stretch (see Decisions Log). **Current bottleneck is growth/distribution, not features or stability.**
- **Ultimate Goal:** Sustainable Play Store growth + AdMob revenue + ongoing feature development.
- **Hardware Architecture:** ARM64 machine.
- **Development Environment:** WSL (Ubuntu) on Windows; Python virtual environment at `backend/.venv`; Android Studio + Gradle run on the Windows side.

---

## 🚨 CRITICAL: This Is a Live Product Now

**Real users have the app installed with real coins, trophies, tickets, and streaks — and real ad revenue is flowing.**

- **Economy-changing backend changes are backward-compatibility risks.** A schema change, a renamed field, or altered gating logic can break the experience for users on an older client build.
- **In-App Update system is now live** (see below) — but it only protects users on builds that already contain the update-checking code. See Decisions Log for the bootstrapping gap this creates for the current release.
- **Test on a real device via USB debug BEFORE shipping to production.** Localhost testing does not exercise WebSocket reconnect behavior, AdMob, Capacitor plugins, Firebase Analytics, or real Google Sign-In token expiry.
- **Prefer Internal Testing track over direct-to-production** for anything touching economy, auth, or ads.

---

## 🎮 Project Overview: Forge — AI Trivia Showdown

A real-time multiplayer mobile quiz game. Players enter **ANY** topic → AI generates a custom quiz → players compete live via WebSockets using a 4-digit room code. Live on Google Play Store, package ID `com.devsolanki.forge`.

---

## 🪓 Website vs App Workflow Split (unchanged)

- **Website (`forgetrivia.online`):** Frozen except for `app-ads.txt` (required for AdMob verification).
- **App (Android via Capacitor):** Primary development priority.
- **Backend Stays Unified:** Never forked. Feature gating is UI-only.

---

## 💰 Economy System (stable, unchanged this session)

- **Coins:** 200 starter, standard win/ad/pot sources, standard sinks. Pure balance, no reset logic.
- **Trophies:** 50 starter, never spent, standard tier/floor system. **LIVE (July 2026):** Trophies are now exclusively earned/lost through Duel Mode (+8 win / −5 loss, floored at 0) — `solo_rewards()` grants coins only. Solo trophy grants removed.
- **Generation Tickets:** Pure persistent balance (architecturally identical to coins, redesigned July 2026). 1 free custom-topic generation/day, resetting at midnight UTC (5:30 AM in India; Dev cut it from 2 in Dec 2026; isolated counter, only date-sensitive logic in the whole system), then spends from ticket balance. Earned via coins (25/ticket), ads (5/day cap + 2-min cooldown), Daily Reward.
- **Daily Reward:** 7-day cycle, terminates permanently after first Day-7 completion (`reward_cycle_completed` flag).

Full mechanics unchanged from prior versions — see Supabase schema below for the authoritative field list.

---

## 📣 Ads System — LIVE, real revenue flowing (July 2026)

> Observed real-world data: ~$0.92 eCPM (India-heavy traffic — structurally normal for this market, not a technical problem, see Decisions Log). Low show rate (~22%) is expected given the preload-everywhere architecture, not a bug.

### Ad Formats

Wrappers live in `frontend/app/admob.js`, all via `@capacitor-community/admob`:

1. **`RewardedAd`** — standard opt-in rewarded video. Preloaded at boot.
2. **`Interstitial`** — plain, non-rewarded. Preloaded at boot. Now the ONLY interstitial format actually used (see below).
3. **`RewardedInterstitial`** — fully built and functional (confirmed exact plugin method/event names against `node_modules`), but **currently unused/dormant**. Real usage data showed poor player understanding/engagement with this format, and free generations are already abundant via other sources — not worth the added complexity right now. Code is intentionally left intact for future revival with a higher-value reward. **Do NOT auto-preload this at boot** — nothing calls it currently, preloading would be a 100% wasted ad request.

### Unity Ads mediation (Android and iPhone)

- **Android:** the adapter line in `android/app/build.gradle`.
- **iPhone:** a package reference inside `ios/App/App.xcodeproj`, pinned to the commit of adapter 4.21.0.0. **Don't add it to `CapApp-SPM/Package.swift`:** `cap sync ios` rewrites that file on every build. The `-ObjC` linker flag must stay, because Google's SDK finds the adapter by class name and the linker drops it otherwise, with no error.
- **Keep `@capacitor-community/admob` at exactly 8.2.1** unless there is a reason to move. It pins Google's iPhone SDK to 13.11.0, the version adapter 4.21.0.0 was built with. From 8.3 on it adds a third-party native package (`webview-native-ui`) we have no use for, and 9.x needs Capacitor 9.
- Since 8.1 the plugin keeps one ad per ad unit and drops it when the ad closes. **Load the next ad after the close event, never while one is on screen,** or every second ad fails.

### Privacy message for Europe, the UK and Switzerland (`frontend/app/consent.js`)

- Google's User Messaging Platform (inside the AdMob plugin) decides by location who is asked. **No ad request and no analytics before `Consent.canRequestAds`.** Collection is off by default in `AndroidManifest.xml` and `Info.plist`; only `consent.js` turns it on.
- Players there first say whether they are 16 (the highest consent age in those countries). Under 16: no form, ads tagged `tagForUnderAgeOfConsent`, no analytics, no Apple tracking prompt. The answer never leaves the device.
- The form itself lives in **AdMob > Privacy & messaging > European regulations**. **It must stay published:** without it Google answers every player worldwide with an error and no ads load. Every ad partner added to mediation must also be added to that message.
- Consent mode has to be on in that message (advertising and analytics purposes), or a refusal does not reach Firebase Analytics.
- Settings shows "Privacy choices" only to players who were asked. The user ID is not sent to analytics for them.
- To test: a phone with a VPN set to the UK, after clearing the app's data.

### Current Ad Triggers, By Mode — FINAL architecture (tap-driven only, no background timers)

**Solo Mode (Quick Pick AND Custom Topic — both, per current spec):**
- **2X Coins / No Thanks** — replaces Play Again/Back Home on results screen when player earned coins (5+ correct). Tap-triggered, immediate.
- **"No Thanks" decline tracking** (`soloDeclineDouble()` in `results.html`) — separate persistent counters for Quick Pick vs Custom Topic (`forge_qp_declines` / `forge_custom_declines`). On the **2nd consecutive decline** for either topic type → plain `Interstitial` shows, then navigates home, counter resets. Tapping 2X Coins and watching it through resets that mode's decline counter to 0 as a "thank you," regardless of current count.
- **⚠️ Architecture note:** This flow is 100% tap-driven — there is NO background timer or automatic post-game check anymore. An earlier version used a 5-second `setTimeout` background check (`_runAdFlowCheck`) running independently of what the player tapped, which caused a real production bug: two ad systems could fire near-simultaneously (watch a coins ad, receive a ticket reward instead). This was fully removed and rebuilt as decline-based, eliminating the race condition by construction — only one ad-related action can ever be in flight per results screen now.

**Classic & Team Mode:**
- **Entry Fee Recovery** — shown on loss in a paid room.
- **Double Winnings** — shown when the server says `is_winner`, which means the payout was more than the entry fee. Pays the payout once more, once per game (`ad_bonus` on the wallet).
- **Who gets the pot** (`_pot_winners()` in `websocket.py`): Classic pays the top score. Team splits it evenly between the winning team's players who paid and stayed. A draw refunds everyone. Shares round up to whole coins.
- No interstitial/frequency-cap system exists for these modes — not built.

**Shop Screen:**
- **Watch Ad for Ticket** — 5/day server-side cap + 2-minute client-side cooldown.

### All five rewarded-ad-then-grant flows now have pre-ad staleness checks

`_isSessionLikelyStale()` (heuristic: signed in >50 min ago = likely stale token) is checked **before** every ad plays, not just after — eliminates the "watch a full ad, then get told it didn't count" experience. Applied to: Shop ad-for-ticket, Entry Fee Recovery, Double Winnings, Solo 2X Coins, Daily Reward claim.

### app-ads.txt

Lives at `forgetrivia.online/app-ads.txt`. Must match Play Console's "Developer website" field exactly (protocol + no trailing slash + no www mismatch) or verification fails.

---

## 📊 Analytics — Firebase Analytics, LIVE (July 2026)

**Chosen over PostHog** specifically because Firebase links directly to AdMob (AdMob Settings → Linked services), correlating ad revenue with retention/engagement in one dashboard — valuable given monetization is a core goal. PostHog has no AdMob awareness.

Wrapper: `frontend/app/analytics.js`, via `@capacitor-firebase/analytics`. Method names (`setUserId`, `setCurrentScreen`, `logEvent`) **confirmed correct** against actual installed `node_modules` definitions — no longer just assumed from docs.

**Requires native config**, unlike the ad plugins — `google-services.json` in `android/app/`, plus Gradle wiring (`classpath 'com.google.gms:google-services'` + `apply plugin` in `app/build.gradle`). Linked to AdMob via AdMob Console → Settings → Linked services → auto-creates a matching Firebase project.

**Events currently tracked:**
- Automatic screen views on every `goTo()` navigation.
- `game_started` (play_mode, is_quick_pick, difficulty) — Solo/Classic only, not Team.
- `game_completed` (play_mode, score, total_questions, is_quick_pick).
- `game_abandoned` (play_mode, question_index) — fires on Leave Game. Best available drop-off signal.
- `ad_reward_granted` (trigger, amount) — wired on all rewarded-ad success paths: `entry_fee_recovery`, `double_winnings`, `solo_double_coins`, `streak_rescue`, `shop_watch_for_ticket`.
- `Analytics.identify(userId)` on sign-in (not where the privacy message applies), `Analytics.reset()` on sign-out.

### Crash reports — Firebase Crashlytics (free on the Spark plan)

Dashboard: Firebase console, project `forgeai-trivia-showdown`, Crashlytics. Plugin: `@capacitor-firebase/crashlytics`, same version line as the other two Firebase plugins.

- **Native crashes** need no code. The Android `-ndk` line in `app/build.gradle` adds native signals, which is how a dying WebView takes the app down.
- **JavaScript errors** never crash the app, so `frontend/app/crash-reports.js` sends them as "non-fatal". It covers uncaught errors by itself; for an error you catch and that breaks a feature, call `CrashReports.record(e, 'what failed')`. Lost-connection errors are left out on purpose.
- **Privacy:** no user ID, names, topics or room codes in a report. The privacy page and both store forms say so.
- **iPhone symbols:** the last Xcode build phase uploads them. If it breaks, the Codemagic log says "Crashlytics symbol upload failed" and reports show addresses instead of names.
- **Check a release:** tap the Settings title seven times, close and reopen the app, and "Test report from Settings" shows up under non-fatals within a few minutes.
- **After pulling a change to `package.json`, run `npm ci` before `npx cap sync`,** or the build misses the new plugin.

**Not yet tracked:** Team mode game lifecycle, lobby abandonment (room created/joined but never started), Shop views without purchase, Daily Reward claims as a dedicated event, sign-in/sign-out as dedicated events.

---

## 🔄 In-App Updates — Google Play Core API, LIVE (July 2026)

Wrapper: `frontend/app/app-update.js`, via `@capawesome/capacitor-app-update`. Zero new backend/infra — uses Google's own Play Core library and Play Console's existing per-release **"In-app update priority"** field (0–5, set at publish time).

- **Priority 0–3 (default):** Flexible flow — downloads in background while player keeps playing, small dismissible "restart to apply" toast once ready. Use for all normal polish/bugfix/content releases.
- **Priority 4–5:** Immediate flow — full-screen blocking update UI, rendered natively by Google (not custom-built). Use ONLY for genuinely unsafe-to-keep-running-old-version releases (e.g. economy-breaking changes).

**⚠️ Critical bootstrapping gap — read before using priority 4–5 for real:** The update-checking code only runs on devices that already have a build containing it. Users on pre-this-feature builds have NO listener for this at all — marking a release priority 4–5 does nothing for them; they still need Play's background auto-update or a manual Play Store visit to even reach the first build that contains the checker. **Do not mark a release priority 4–5 until Play Console → Statistics → version distribution confirms most active installs are already on a build that includes this feature.** The transitional release that ships this feature itself should stay at priority 0.

**OTA/Live Update (Capgo or similar) — explicitly evaluated, deliberately NOT implemented.** Would allow bypassing Play Store review entirely for JS/HTML/CSS-only changes, but requires either self-hosting real infrastructure ($0 constraint conflict) or a paid hosted tier, and removes Google's review safety net for an app whose economy has already had several real production incidents this session. Worth a dedicated future evaluation once release stability has a longer track record — not a casual add-on.

---

## 🌐 Online Duel Mode — NOW ACTIVE DEVELOPMENT (July 2026)

> **Status change:** Moved from "design spec, not started" to actively being built — this is now the single biggest feature on the roadmap. Goal: a genuine second pillar for the game (competitive replay value) that also directly attacks the current growth bottleneck (near-zero conversion from LinkedIn/Instagram/Discord-indie-dev-group posting — wrong audiences for a casual mobile game, see Decisions Log) via built-in virality.

### Phase 1 — Async Challenge Mode ("Challenge a Friend") — REMOVED (December 2026)

Dev removed it because it got almost no use. Don't rebuild it without asking. Released apps up to Android 1.6.9 / iOS 1.1.3 still show the button: the server answers `/challenges/*` with FastAPI's default 404, which those apps handle (a toast on create; pending ones are dropped because the message contains "not found"). The database table and the `forge-app` Vercel project were deleted too.

### Phase 2 — Sync 1v1 Duel Queue

Real-time matchmaking within ±100 trophies, 30-second wait window with **live online-in-queue count shown** (skip straight to bot-fallback offer if count is 0, rather than a fake 30s wait), 25-coin entry fee per player (pot = 50 coins, winner takes all — reuses the existing `ROOM_ENTRY_FEE`/`_charge_room_entry_fees`/pot-split pattern already proven in Classic/Team, same shape with exactly 2 players).

**Questions:** drawn from the static Quick Picks bank only (not live AI) — keeps Duel mode fully isolated from the ticket/generation economy, and guarantees both players get the identical question set for a fair match.

**Timer:** 15 seconds per question — shorter than standard Medium (20s) to keep real competitive pressure and reduce cheating window, but deliberately not shorter than existing Hard mode (10s) so it doesn't feel like pure reflexes over knowledge.

**Topic selection flow:** both players shown the same 3 random bank topics → each picks independently → same pick on both sides → 3–5s confirm pause → game starts on that topic. Different picks → reuse the existing Team Mode topic-randomizer spin UI directly (already built, no new UI needed) → lands on one of the two chosen topics → game starts.

**Tiebreaker:** if scores are exactly level after the final question, one extra bank question decides it (sudden death) — avoids an anticlimactic draw in a mode specifically about "who's better."

**Engagement add-ons (small, cheap, worth building alongside core mechanics):**
- One-tap Rematch on the results screen — re-queues the same two players directly, skips matchmaking.
- Opponent trophy count shown before match starts ("You: 73 🏆 vs Them: 68 🏆") — pure stakes-building, zero new backend needed.
- Preset emoji reactions at match end (👏 😤 🔥) — adds personality without the moderation risk of open chat between strangers. Deliberately NOT free-text chat.
- Lightweight head-to-head record shown if two players are matched again later ("2–1 vs this player") — proven retention hook in casual competitive games.
- Streak fire badge (already built for Solo) carried over into Duel for visual consistency, zero new UI cost.

This phase DOES touch the live economy (entry fees, payouts) — treat with the same caution as the existing Classic/Team entry-fee system. Do not start Phase 2 implementation until Phase 1 has been live and stable for a real stretch.

### Phase 3 — Ticket Duel Mode (future, after Phase 1 + 2 are live and stable)

A second, distinct duel variant using **Generation Tickets** instead of coins as the stake — entry: 1 ticket per player, pot: 2–5 tickets depending on stake tier (mirrors the planned Casual/Pro/High Stakes coin room tiers).

**Unique mechanic (not a reskin of Phase 2):** both players each pick one topic; the match draws **5 questions from each player's chosen topic** (10 total), rather than a single randomly-chosen topic. This makes both players' topic choice matter for the whole match, not just a coin-flip randomizer outcome — a genuinely different competitive shape from Phase 2, not just a different currency skin.

**Requires bank support for partial draws** — `get_quick_pick_questions()` currently returns a full 10-question set per call; this mode needs it callable for exactly 5 from two different topics and interleaved/shuffled together, which is a small extension to `quick_picks.py`, not a rewrite.

Since this uses tickets (not coins), it's naturally isolated from the coin economy — reduces blast radius risk relative to Phase 2, similar reasoning to why Phase 1 avoided touching the coin economy at all.

### Tickets Leaderboard — reconsidered, now conditionally justified

Previously recommended against (tickets were purely a spend-gate resource, no skill signal — ranking on it would reward hoarding, not skill). **Revisit once Phase 3 ships**: at that point, ticket count reflects competitive duel success, not just accumulation — the original objection no longer applies. Do NOT add a Tickets tab to the leaderboard before Phase 3 exists; it would still just reward hoarding today.

### Explicitly not decided yet — do not assume defaults, ask before building

- Whether ranked ladder/seasonal reset applies to Duel mode at all, or if it's purely casual.
- Whether Duel results feed into the existing trophy tier system or need their own separate rating.
- Anti-abuse: entry-fee duels (Phase 2 and 3) create a real incentive for someone to run two accounts on one device and "duel themselves" to farm coins/tickets risk-free. Known open question, not yet mitigated — worth a fraud-detection pass before Phase 2 goes live with real stakes.

---

## 📢 Growth & Distribution — new focus area (not code, but part of current priorities)

- Marketing channels tried (LinkedIn, Instagram static posts, Discord indie-dev groups) yielded near-zero conversion — **channel mismatch, not an app-quality signal.** LinkedIn/Discord-dev-groups reach the wrong audience (professionals/developers, not casual players); static Instagram posts get suppressed without engagement momentum.
- **Better-fit channels identified:** short gameplay clips (Reels/YouTube Shorts, NOT TikTok — banned in India) showing real fun moments rather than announcement posts; direct WhatsApp/Telegram sharing into college/friend groups (likely highest-leverage given current network); trivia-focused subreddits with genuine engagement; free Play Store ASO (screenshots/description/keywords).
- Video editing: CapCut (free, mobile, no editing background needed) — record via Android's built-in screen recorder, trim to 10–20s, auto-caption, export.

---

## 💻 Local Development (unchanged)

Frontend dir rule, router caching gotcha, USB debug testing flow, AdMob test-device registration — all unchanged from prior versions, see previous file revisions for exact commands.

---

## 🏗️ Technical Stack (unchanged, now includes analytics + update layers)

HTML/CSS/Vanilla JS frontend, FastAPI backend, Supabase mirror, Capacitor→Android, Claude Haiku 5.5 for custom topics (chosen for its price and because Google's Gemini terms ban apps likely used by under-18s; ask Dev before using a dearer model or any paid test; `ai.py` streams, so a game starts on question 1 while the rest are written), FastAPI WebSockets, Docker→Cloud Run, AdMob (LIVE), Firebase Analytics (LIVE, linked to AdMob), Google Play In-App Update API (LIVE).

---

## 🗄️ Supabase Schema (unchanged)

```text
leaderboard : google_id (PK), display_name, coins, trophies,
              daily_streak, last_played_date, updated_at,
              tickets_today, ad_tickets_used_today, last_ticket_date,
              free_generations_used_today, last_free_generation_date,
              last_reward_date, reward_day, reward_cycle_completed
donations   : id (PK), upi_txn_id, status, amount
donor_leaderboard : SQL VIEW - read only
```

---

## 📁 Project Structure (updated)
forge/
├── CLAUDE.md
├── android/
│   └── app/
│       ├── google-services.json      ← Firebase config (native, not in JS)
│       └── build.gradle              ← google-services plugin applied
├── backend/app/
│   ├── models/quiz.py                ← generation_source field
│   ├── routers/http.py               ← /account/delete, /tickets/bonus-generation-grant
│   └── services/
│       ├── bank.py                   ← question bank: save and reuse AI-written questions
│       ├── profiles.py               ← delete_profile()
│       └── tickets.py                ← pure balance model
└── frontend/
├── web/
│   ├── app-ads.txt               ← actively maintained
│   └── privacy.html              ← updated for iOS ATT/IDFA/Unity Ads/Firebase disclosure
└── app/
├── admob.js                  ← RewardedAd, Interstitial (active); RewardedInterstitial (dormant, kept); ATT object (App Tracking Transparency, iOS)
├── sound.js                 ← Sound: music and effects player; files in audio/, built by tools/audio/make_audio.py and make_music.py
├── analytics.js              ← Firebase Analytics wrapper
├── app-update.js             ← Google Play In-App Update wrapper; confirmed iOS no-op safe by inspection
├── look.css, icons.js, art.js ← the app's look: shared styles, icon sprite, topic covers and characters (Milestone 96)
├── index.html                ← _isSessionLikelyStale(), _markLocalEconomyWrite(), all API.* error paths fixed; safe-area CSS vars + viewport-fit=cover; iOS zoom tuning; ATT boot sequencing; CookieConsent gated web-only
├── supabase-client.js        ← lbUpsertPlayer() fixed, lbDeleteProfile() added
└── screens/
├── results.html           ← soloDeclineDouble() tap-driven ad flow; Custom Topic bonus-generation button removed
├── game.html               ← tutorial 50/50 made server-authoritative via use_powerup + tutorial_demo flag
├── lobby.html              ← tutorial overlay reparented to document.body (WebKit zoom fixed-position fix)
├── home.html               ← highlight tour reparent timing hardened (double-rAF)
├── tutorial-summary.html   ← duplicate forge_show_mode_highlight flag-set removed (Milestone 77)
├── daily-reward.html     ← payload bug fixed, pre-claim staleness check added
├── shop.html             ← 2-min ad cooldown, staleness check
└── settings.html         ← Delete Account flow

forge/capacitor.config.json  ← ios.contentInset changed to "never"
forge/ios/App/App/Info.plist ← NSUserTrackingUsageDescription added
forge/supabase/migrations/202608080001_leaderboard_read_policy.sql ← public SELECT policy fix

---

## ✅ Milestone Tracker

| # | Description | Status |
|---|-------------|--------|
| 1–51 | (see prior versions — architecture through Shop ad cooldown) | Done |
| 52 | Firebase Analytics integration — screen tracking + game/ad event tracking | Done |
| 53 | Critical bug fix: Daily Reward claim `ReferenceError` (undefined `payload`) causing every claim to silently fail | Done |
| 54 | Auth-staleness hardening round 2 — fixed 4 `API.*` methods swallowing real error text, added pre-ad `_isSessionLikelyStale()` checks across all 5 rewarded-ad flows | Done |
| 55 | Solo ad-flow architecture rebuild — removed race-condition-prone background timer, replaced with tap-driven decline counter | Done |
| 56 | Custom Topic decline flow simplified: RewardedInterstitial → plain Interstitial (real engagement data), RewardedInterstitial kept dormant | Done |
| 57 | Google Play In-App Update API integration — flexible/immediate via Play Console priority field, zero new backend | Done |
| 58 | Solo trophy removal — `solo_rewards()` grants coins only; trophies now Duel-exclusive | **Done — NOT device-tested** |
| 59 | **Sync 1v1 Duel Queue (Duel Phase 2)** — full build: matchmaking WS (`/ws/duel/queue`, ±100 trophies widening after 15s, same-IP block, live queue count), unranked bot fallback (no fee/trophies, 5-coin win consolation), 25-coin entry / 50-coin pot, bank-only questions (10 + 3 sudden-death reserves), 15s timer, topic pick + spin, forfeit-beats-score with 25s grace, rematch, emoji reactions, head-to-head record, `duel.html` + home card + game/results integration | **Done — NOT device-tested** |
| 60 | **Daily Lucky Draw** — server-rolled 8-segment wheel (`/lucky-draw/spin`, once/day gate + one rewarded-ad respin/day in profile store), coin prizes 5–50 + 1–2 tickets + rare 200-coin jackpot, `lucky-draw.html` wheel animation lands on server-chosen segment, home banner, `lucky_draw_spin` + `ad_reward_granted` analytics | **Done — NOT device-tested** |
| 61 | **Duel in-game emoji reactions** — reusable emoji bar on the game screen (duel only, 5 presets 👏😤🔥😂🤯 matching the server allowlist in `websocket.py`'s `duel_reaction` handler), 2.5s client-side spam cooldown, own reactions float from YOUR side of the VS banner / opponent's from theirs; results-screen reaction row expanded from 3 → 5 to match. Zero backend changes — the existing `duel_reaction` action already had no game-phase gating. | **Done — NOT device-tested** |
| — | **Async Challenge Mode (Duel Phase 1 — viral growth loop)** | Removed December 2026 (almost no use) |
| — | **Emoji economy (future):** purchasable emoji packs (coin sink!) and/or level/trophy-tier unlock emojis — extend the preset allowlist server-side per-user; keeps preset-only moderation model | Not started — design when Duel is device-tested |
| 62 | **Real Profile page** — new `screens/profile.html` (avatar, name/email, rank tier badge + progress bar to next tier, coins/trophies/tickets/streak/solo-win-rate/games-played grid, lifetime Duel W/L/T record, sign out). PROFILE nav now routes here when signed in (old bottom sheet superseded; sign-in modal still used when logged out). Duel record tracked client-side in localStorage (`forge_duel_wins/losses/ties`), human matches only, counted once per match via `State._duelRecordCounted` guard in `results.html`. Router: `profile` registered in `Screens` + `SCREEN_GUARDS` (requires sign-in). Future: owned emoji packs surface here | **Done — NOT device-tested** |
| — | Duel results screen polish (richer win/loss presentation) | Partially done — revisit after device test |
| — | Ticket Duel Mode (Duel Phase 3 — dual-topic 5+5 mechanic) | Not started — after Phase 2 stable |
| — | Tickets Leaderboard tab | Deferred — contingent on Phase 3 shipping first |
| — | Classic/Team mode interstitial system | Not started |
| — | Daily Lucky Draw | Done (see #60) |
| 63 | **Power-Up system v1** — first recurring coin sink. 4 types: 50/50 (30🪙, removes 2 wrong), Time Freeze (25🪙, +5s), Double Points (40🪙, 2x next answer — consumed even if wrong), Time Steal (35🪙, duel-ONLY, −5s opponent clock). Bought in Shop (`/powerups/state` + `/powerups/buy`, Google-token-verified), inventory in profile store (`powerups` dict, same pattern as tickets). Used in-game via `use_powerup` WS action (added to sanitize allowlist): server-authoritative — 50/50 wrong-indices sent privately, freeze re-arms the server round timeout, double applied at scoring time, steal broadcast to opponent socket. **Duel caps: max 2 power-ups/match, never the same type twice** (`duel_powerups_used` on Room). All modes get the bar; `POWERUP_USED` broadcast shows everyone who used what (never the effect internals). `powerups.py` service + Shop grid UI + game.html floating bar (raised above the duel emoji bar) | **Done — NOT device-tested** |
| — | Power-Up system | Done (see #63) |
| 64 | **Duel tiered scoring + match drama** — duels no longer use the 500–1000 continuous speed curve (made exact ties, and thus sudden death, practically impossible). Duel-only: correct = 100 + speed-tier bonus (fast ≤⅓ timer +50, mid ≤⅔ +25, slow +0), NO streak multiplier — scores land on 25-point steps so equal-skill matches genuinely tie. Solo/Classic/Team scoring untouched (blast-radius rule). **Final Stretch:** last 3 main questions worth 2x (comeback mechanic; announced via banner + persistent tag; never applies to sudden-death extras). Frontend: live score-gap chip under VS banner (▲ AHEAD BY N / ▼ BEHIND / ⚡ TIED), full-screen sudden-death flash + red pulsing timer, speed-tier chip on reveal (⚡ FAST +150 etc. — teaches the new scoring). Server sends `speed_tiers` + `final_stretch` in duel reveal payloads, `final_stretch` on QUESTION. `round_speed_tiers` field on Room | **Done — NOT device-tested** |
| 65 | **Duel rank badges + Classic/Team interstitial + analytics** — (a) VS intro now shows each fighter's trophy tier (ROOKIE→GRANDMASTER, mirrors PF_TIERS; opponent shows 'PRACTICE BOT' for bot duels) for stakes-building. (b) Classic/Team results HOME exit now fires a tap-driven, frequency-capped interstitial (`_maybeShowMultiplayerInterstitial`, every 2nd multiplayer exit via `forge_mp_exit_count`) — the only mode pair that previously had zero interstitial revenue; **skipped if a rewarded ad (Double Winnings / Entry Fee Recovery) already played on that screen** so ads never stack. (c) New analytics: `duel_completed` (outcome/forfeit/sudden_death_rounds/my_score), `sudden_death_reached`, `interstitial_shown`. (d) **Bug fix:** `analytics.js` only defined `track()` but 7 call sites used `Analytics.logEvent(...)` (power-up buy/use, lucky draw, new duel events) — would throw `TypeError` at runtime; added a `logEvent` alias forwarding to `track` | **Done — NOT device-tested** |
| 89 | **Playing with friends: leaving, host handover, group rematch, duel VS pause** — Close codes 1000/1005 mean the player chose to leave, so they go from the lobby at once; any other code is a lost connection and the seat is kept for 60s. If the host goes, the longest-waiting player becomes host, and a host who only lost connection gets the role back. The server tells each player with `LOBBY_ROLE`; only apps that send `?proto=2` can take over, because older apps have no start button for guests. PLAY AGAIN rejoins the same room with `play_again=1`: the first player back reopens the lobby and hosts (`_reopen_lobby()` must reset all money fields), and the results screen polls `GET /rooms/{code}` to say who is waiting. Empty lobbies and finished rooms live 5 minutes. Refused joins carry `closed: true`, which sends newer apps home. Duel topic choices are sent 3s after both players connect (server-side, so older apps get it too) | **Browser-tested with several players and with 1.6.9, NOT device-tested** |
| — | OTA/Live updates (Capgo) | Deliberately deferred — see notes above |
| — | Repo migration to `~/forge` | Not started |
| 66 | **Web build gating** — `frontend/web/screens/home.html` now blocks Solo/Create/Join behind a "Get the App" CTA + Play Store link when `ForgePlatform.config.isWebsite` is true. Closes the loophole where any web visitor could play unlimited full games with zero ad/economy gating. Challenge Mode recipients (`challenge.html`, separate screen) are unaffected — still get their one free game as designed | Done |
| 67 | **Force-update blocking overlay** — `app-update.js`'s immediate-update flow previously let players silently continue on the old build if they tapped Android's back button during a priority-4/5 update prompt (Play Core resolves back-button-cancel as a rejected promise, not a hard block). Added a genuine full-screen, non-dismissible overlay (`#force-update-overlay` in `index.html`) shown when a re-check after cancellation confirms the update still isn't installed. Also re-checks on every app `resume`, not just cold boot | Done |
| 68 | **AdMob Mediation — Unity Ads** — Unity Ads adapter (`com.google.ads.mediation:unity:4.18.1.0`) added to `android/app/build.gradle`, two mediation groups (Rewarded, Interstitial) created in AdMob Console, both confirmed "Active" with Unity correctly appearing as a bidding-mode ad source. Verified structurally correct via AdMob's Ads Activity report (Unity row present, 0 wins so far — expected at low volume, not a bug). AppLovin MAX account created, pending their manual app-review approval before it can be added as a second mediation source | Done — Unity live, AppLovin pending approval |
| 69 | **Power-up repricing** — Original prices (25–40 coins) sat *above* the Generation Ticket's 25-coin anchor despite power-ups being single-round, mostly-cosmetic consumables. Repriced below the ticket, scaled by real impact: Time Freeze 10, 50/50 15, Double Points 15, Time Steal (Duel-only) 20 — still costs roughly a full Solo win, avoiding both "too expensive to bother" and "cheap enough to spam" | Done |
| — | **Duel Phase 2 + Lucky Draw + Profile page — now device-tested** | Confirmed working on Internal Testing after fixing a branch/deploy mismatch (see Decisions Log) — Milestones 59–60 upgraded from "Done — NOT device-tested" |
| 70 | **Persistent Auth — Supabase Session Migration (LIVE)** — Replaced raw Google ID token auth (which expired every ~1hr with no reliable native silent-refresh path) with Supabase Auth. Native/web sign-in now calls `supabase.auth.signInWithIdToken()`; supabase-js manages long-lived session refresh entirely client-side via `onAuthStateChange()` — no timers, no native plugin calls after initial sign-in. Backend `_verify_google_token()` in `http.py` rewritten to verify Supabase-issued JWTs via `PyJWKClient` against Supabase's JWKS endpoint (ES256 asymmetric signing — see Decisions Log for why this wasn't HS256 as expected), recovering the original Google `sub` from `user_metadata.sub` so every existing `profiles.json`/`leaderboard.google_id`/challenge record kept working unchanged. Confirmed on-device: existing account resumed instantly, brand-new account survived 1hr15min background + Shop + Daily Spin + ticket purchase + gameplay with zero re-auth prompts | **Done — device-tested, confirmed working** |
| 71 | **First-Time Tutorial (LIVE)** — Full guided onboarding: `tutorial-intro.html` (sign-in-or-guest choice, reward disclosed upfront) → Home's one-time spotlight tour (Leaderboards → Shop → Create → Team → Duel → ends on the real Solo card) → a genuine guided Custom Topic Solo game (`game.html` gains `State._inTutorial` awareness: contextual tooltips, two demo-only power-ups granted client-side only, per-step skip that completes just the current game step) → `tutorial-summary.html` completion screen granting +20 coins/+1 ticket via the new account-gated `/tutorial/claim-reward` endpoint (prevents uninstall/reinstall farming — guests get no reward, just a "sign in anytime" note). `forge_tutorial_completed` in localStorage is the single source of truth for "has this device seen the tutorial," set only on real completion | **Done — device-tested, confirmed working** |
| 72 | **Ad logic simplification** — Replaced three overlapping, independently-triggered interstitial/rewarded systems (Quick-Pick-only interstitial, multiplayer 2nd-exit counter, Custom Topic decline-counter rewarded interstitial) that could fire near-simultaneously with a single rule: one plain interstitial on every Results exit, any mode, any topic, skipped only if a rewarded ad already played on that same screen. Custom Topic's "watch ad for +1 free generation" restored as a simple always-visible opt-in button (`customTopicWatchForBonus()`), no decline counter | Done |
| 73 | **Leaderboard tab-switch race condition (fixed)** — A slow initial 'coins' fetch could resolve *after* the player had already switched to Trophies/Streak, silently overwriting the newer tab's data back to coins. Fixed by checking `tab === _lbActiveTab` before touching the DOM in `_lbLoad()`'s every branch — same "is this response still relevant" pattern as `refreshUserProfile()`'s existing de-duplication guard | Done |
| 74 | **iOS TestFlight pipeline live** — Apple Developer Program approved, Codemagic wired up, first signed build confirmed installable and working on a real device via Internal Testing | Done — device-tested |
| 75 | **iOS Google Sign-In fixed** — missing `GIDClientID` in `Info.plist`, then a Supabase iOS-Client-ID allow-list gap, both found and fixed (see Decisions Log) | Done — device-tested |
| 76 | **Unity Ads mediation — root cause found, now live** — 0% match rate for 15+ days despite correct Gradle/mapping/SDK config; actual cause was an incomplete payout profile withholding real bidding demand account-wide (see Decisions Log) | Done — awaiting 24-48h confirmation of non-zero match rate |
| 77 | Fix Home mode-highlight tour re-triggering `State._inTutorial` after tutorial completion — removed the duplicate `forge_show_mode_highlight` flag-set from `tutorial-summary.html`'s `_tsumMarkCompleted()`, leaving `tutorial-intro.html`'s `_tutProceed()` as the tour's only trigger point | Done — device-tested, confirmed fixed |
| 78 | **Tutorial 50/50 made server-authoritative** — root cause was deeper than the original client-side guess bug: the tutorial's demo power-ups were never real server-side grants at all, so there was no safe way to compute "wrong" options client-side. Rebuilt as a genuine `use_powerup` WebSocket call with a `tutorial_demo: true` flag; server (`websocket.py`) grants it free and one-shot-per-question, gated off once `tutorial_reward_claimed` is true for signed-in accounts, unconditional for guests. Tutorial 50/50 now behaves identically to a real paid use — server decides which 2 wrong options to remove, never the correct one | Done — device-tested, confirmed fixed |
| 79 | **Leaderboard blank-screen bug — root cause confirmed and fixed.** Supabase RLS was missing a public `SELECT` policy on `public.leaderboard` — existing policies allowed row-scoped upserts (a player's own row) but never granted read access across the full table, so the ranked-list query (`ORDER BY ... LIMIT 50`) silently returned empty while a signed-in player's own row/rank continued to update normally. Added `leaderboard_public_read` SELECT policy via migration `202608080001_leaderboard_read_policy.sql`. Also hardened `_lbLoad()` with a hard 8s timeout and real error-detail surfacing so any future failure is diagnosable on-screen instead of presenting as a dead blank list | Done — device-tested, confirmed fixed |
| 80 | **iOS layout overhaul** — `viewport-fit=cover` + `env(safe-area-inset-*)` CSS vars added so screen top bars (back/profile buttons) render below the notch/status bar instead of underneath it; `capacitor.config.json`'s iOS `contentInset` changed to `"never"` (was letting WKWebView auto-inset/shrink the whole page); added a tunable `html[data-forge-os="ios"] .screen { zoom: 1.15 }` to correct WKWebView rendering the fixed-px pixel-font layout smaller than Android's Chrome WebView at identical CSS values — tuned live against a real device across several passes (1.12 → 1.2 → settled at 1.15) | Done — device-tested, confirmed fixed |
| 81 | **iOS tutorial/highlight overlay misalignment (WebKit `zoom` bug) — fixed.** Root cause: WebKit computes `position: fixed` inconsistently for elements nested inside a `zoom`-scaled ancestor — the Lobby tutorial's ring/tooltip/dim overlay are static HTML inside `#screen-lobby` (which now carries the Milestone 80 `zoom`), so their fixed-position coordinates were being computed relative to the zoomed container instead of the real viewport. Fixed by reparenting those three elements to `document.body` on first paint (matching the pattern the Home screen's tour already used, which never had this bug since its overlay elements are created fresh and appended to `document.body` directly) plus a double-`requestAnimationFrame` wait before measuring target coordinates, ensuring the zoomed layout has fully settled first | Done — device-tested, confirmed fixed |
| 82 | **iOS ATT (App Tracking Transparency) flow implemented** — Apple-compliant "soft ask" pre-explainer modal (`#att-explainer-modal`) shown once before the real system tracking prompt, single-path "Continue" CTA (no separate accept/decline that could let someone dodge the real dialog, per Apple 5.1.2(i)). Tapping Continue calls `AdMob.requestTrackingAuthorization()` via a new `ATT` object in `admob.js`; boot sequence (`index.html`) now awaits `_maybeRunATTFlow()` before any AdMob init/preload runs, guaranteeing correct call order. Re-checks silently (no repeat UI) on every subsequent app open, standard ATT behavior. `NSUserTrackingUsageDescription` added to `Info.plist`. Confirmed firing correctly on a real device after ruling out a stale-build/cache false negative on the first attempt | Done — device-tested, confirmed working |
| 83 | **Cookie consent banner gated to web-only** — was showing on every native app first install despite doing nothing functional there (its accept/decline only toggled `window.__adsenseNPA`, which nothing in the native app reads — AdMob, not AdSense, is used in-app). Confusing/alarming for first-time installers and unnecessary since ATT (Milestone 82) is the real, functioning iOS ad-consent mechanism. `CookieConsent.init()` now early-returns unless `PLATFORM.isWebsite` | Done |
| 84 | **Removed Custom Topic "Watch Ad for +1 Free Generation" button** — on iOS, this AdMob rewarded-interstitial ad unit was rendering as an inline button/end-card rather than a full-screen video, producing a 4-button results screen (2X Coins / No Thanks / Watch Ad / Challenge a Friend) that looked cluttered and broken. Removed `customTopicWatchForBonus()` and its button/wrapper entirely from `results.html`; `RewardedInterstitial` in `admob.js` stays dormant/intact per its existing "kept for future revival" status, just with this one active call site removed. Results screen is back to a clean button set | Done |
| 85 | **Challenge a Friend button styling fixed** — was using plain `.btn-secondary` (indistinguishable from a generic Cancel/Back button, read as visually broken/"out of place") with a redundant inline `margin-top` fighting the parent's flex `gap`. Added a dedicated `.btn-challenge` class (yellow-accented border/background/text) and removed the redundant margin | Done |
| 86 | **App Store Connect submission prep** — Age Rating and App Information sections completed. `Info.plist` usage-description audit completed against every native plugin in use (Browser, LocalNotifications, Firebase Messaging, Google Sign-In, AdMob/ATT) — no missing keys found, `NSUserTrackingUsageDescription` was the only real gap and was closed by Milestone 82. Privacy policy (`forgetrivia.online/privacy.html`) updated to cover iOS-specific data flows: ATT/IDFA tracking disclosure, Unity Ads mediation, Firebase Analytics/Cloud Messaging — previously written web/Android-only with an outdated "future Android app" reference. App Store Privacy Nutrition Label drafted (Device ID marked as used for tracking — Yes, matching the ATT implementation; Contact Info/Identifiers/Usage Data disclosed, all other categories Not Collected). Full App Store marketing copy written: subtitle, keywords, promotional text, full description, and App Review Notes (guest-path + Google Sign-In test instructions, AdMob test-ad-unit disclosure, Duel bot-fallback timing note) | Done |
| 87 | **Android 1.7.0 (versionCode 70), tutorial fixes** — carries the Aug 24-26 tour/Daily Reward fixes to Android, plus: guests get a generated name (`ensurePlayerName()`; before, every guest hit "No player name set." and could not start any game); dim layers now have a real hole over the target (`tutorialDimHole()`), since raising z-index inside `.screen` can never beat an overlay on `document.body`; power-up coaching no longer throws a `ReferenceError`; the `hashchange` listener ignores the hash `goTo()` just set, so `on*Show()` hooks run once instead of twice; the guest placeholder `State.user` is dropped when the tutorial game ends. `cap sync android` also registered the Apple sign-in plugin on Android (unused there) | **Browser-tested as a guest, NOT device-tested** |
| 88 | **Layout repair for phones and tablets** (Dec 2026) — text was 4–8px in most places; small labels now use Nunito at 11–12px and pixel-font text is 9px or more. **Don't add text under 9px, or pixel-font sentences.** Tablets scale the whole layout through `--ui-zoom` in `index.html` instead of showing a phone-width column. The iPhone-only `zoom: 1.15` is gone because it only made up for the tiny text. `backdrop-filter` was removed from `.screen`: it trapped every `position: fixed` popup inside the column and added a blank scroll area to the game. **Never put `backdrop-filter`, `filter` or `transform` on `.screen`.** Measure elements with `screenRect()`, not `getBoundingClientRect()`, when placing something on `<body>` | **Done — NOT device-tested** |
| 89 | **App-like behaviour and tutorial highlights** (Dec 2026) — the page can no longer be zoomed, bounced or text-selected. Capacitor only turns off pinch on iOS; double-tap zoom still worked, so keep `maximum-scale=1, user-scalable=no` in the viewport tag. Bottom tabs are five equal columns with one icon size. Tour steps call `revealTarget()` and then `followTarget()` (`index.html`), which keeps the ring on the button through scrolling, rotation, the keyboard and late data. **Use those two for any new highlight; don't measure once.** The old misalignment (up to 140px on an iPad when simulated) fits older WebKit reporting positions divided by CSS `zoom`. The guided lobby picks the first Quick Pick if no topic was chosen, because START is disabled without one. Tablet landscape uses the full width; sheets use `--sheet-w`. Checked in Chromium and WebKitGTK | **Done — NOT device-tested** |
| 90 | **Room invites and rating requests** — INVITE FRIENDS in the lobby opens the share sheet with `https://www.forgetrivia.online/join/CODE` (`invite.js`). Android opens the app straight from that link (App Links: the manifest filter plus `web/.well-known/assetlinks.json`, which must hold the Play **app signing** key's SHA-256, not the upload key's). Everywhere else `web/join.html` shows a Join button that uses `forgetrivia://join/CODE`. Always share the `www` address: the bare domain redirects and App Links don't follow redirects. `review.js` asks for a store rating 2.5s after a win (from the 3rd finished game, at most every 60 days, never after a tap); solo counts as a win at 70% correct. Never put a button or a "do you like it?" question in front of the rating sheet: store rules. iPhone Universal Links are not set up (needs Associated Domains in the Apple account) | Not device-tested |
| 91 | **Policy pages match the app; account deletion is complete** (Dec 2026) — `/account/delete` now also removes the push token and the Supabase sign-in record (kept only when a second linked account still uses it). The AI provider is named only in `privacy.html#ai-provider`: change it there. `privacy.html#delete-account` is the page Play Console's deletion links should use. When the app starts collecting something new, update both pages, Play's Data safety form and Apple's App Privacy answers. |
| 92 | **Room to breathe on phones and sideways tablets** (Dec 2026) — Dev's S25+ is 384x832 CSS px, which used to trigger the "small screen" rules and squeezed everything. Compact rules now go by **height** (760px and below), never by a 390px width. On the question screen the card and answers share the full height, the topic has its own line, and the combo and 2X badges sit beside the timer inside `.game-stage` (don't make them `position: fixed` again). `.game-wrap` gets `has-powerups` / `is-duel` so bottom space is reserved only when bars are shown. Tablet landscape uses two columns in lobby, settings, profile, results and how-to-play. Upright iPad layout is approved by Dev: keep it | **Done — phone test pending** |
| 93 | **New music and sounds** (Dec 2026) — the beeps were replaced by real audio files: three menu loops and three quieter in-game loops (each game moves both on to the next one), and 16 effects. The effects are calculated by `tools/audio/make_audio.py`. The music was replaced for the new look with the "Block party" style Dev picked (Dec 26): `tools/audio/make_music.py` holds the notes and plays them with the MuseScore General sound set (MIT, notice beside it). The first loop's tune is also in the answer run video. **Everything is in D major / B minor; keep new sounds in that key.** Dev chose to keep the original button tap, answer pick, correct, reward and game start sounds, so `sound.js` still plays those as live tones; don't replace them. The streak sound plays only at 3 and 5 in a row (Dev's choice). The player is `frontend/app/sound.js`: screens call `Sound.win()`, `Sound.buy()` etc. and never touch the audio context. Home music starts as the app opens, without a tap (`Sound.autoStart()`; both Capacitor shells allow it), and the first tap is the fallback. It pauses for ads and when the app goes to the background. **iPhone gotcha:** Capacitor's iOS shell serves media files (mp3, wav, mp4 and so on) without an HTTP status, so `fetch` gives `status` 0 and `ok` false although the file is fine. Never check `res.ok` alone on a bundled media file: iPhone 1.1.5 did, and played no music and none of the file effects. Needs a real-device check: ads on iPhone, a phone call mid-game, loudness on the phone speaker. |
| 94 | **Refined question screen on phones** (Dec 2026) — Dev's own pick after turning down a plain answer list: solid question box with the timer on its top edge, four raised coloured tiles. One block at the end of `game.html`'s styles (max-width 699px). Boxes keep their natural height; **spare height goes around them, never into them** (stretched boxes were rejected). Stars, glows, fire particles, the topic and the "QUESTION LIVE" line are hidden there; `.game-info-row.alert` brings the line back for sudden death. At the reveal the right answer is always green. Tablets are unchanged | **Done — phone test pending** |
| 95 | **Daily challenge** (Dec 2026) — ten Quick Picks questions a day, the same for everyone, changing at midnight India time. It is a Solo room with `daily=True` (`services/daily.py`, `daily.js`, `screens/daily.html`), so the normal game loop plays it. One try per account; leaving early saves the score so far. 2 coins per right answer, no ticket, no power-ups. Guests can play but aren't ranked or paid. Accounts need a play ticket here even while `WS_REQUIRE_TICKET` is off. `GET /daily` answers 404 when `DAILY_CHALLENGE` is off, and the app then hides its card. Needs `supabase/08_daily_challenge.sql` before deploying. |
| 96 | **New look for the whole app** (Dec 2026) — Dev's pick after many drawings (final ones in the project files, `redesign/final/`): white pages, drawn topic covers, block characters with faces, chunky pressable buttons, dark blue questions. **Shared parts live in three files:** `look.css` (colours, type, buttons, lists, sheets, tabs), `icons.js` (`<svg class="ico"><use href="#i-coin"/></svg>`, built by `tools/art/make_icons.js`) and `art.js` (`Art.cover(topic)`, `Art.avatar(name, size, mood)`, `Art.block(color, mood, size)`). Use them for anything new: no emoji icons, no ALL-CAPS copy, no glows or see-through boxes, plain short sentences. The ten ready-made topics have drawn covers; a typed topic gets one made on the phone from its name, at no cost. A screen is `.page` > `.page-head` + `.page-body` (scrolls) + `.page-foot`, and `<nav class="tabbar">` is filled by `renderTabs()`. Screens with a dark top go in `DARK_TOP_SCREENS`, or call `setStatusBar(true)`. `openSignIn()` opens the sign-in sheet from anywhere; `trophyRank()` holds the rank names. In rooms the topic picker is a sheet opened from `#room-topic`; `.topic-chip` buttons carry `data-topic`. How to play is reached from Settings. This replaces the styling described in 88, 92 and 94 (Nunito, the pixel font, panels, stars); their layout rules still hold. The app icon is the laughing trophy Dev picked on 2026-12-26; `node tools/art/make_app_icon.js` writes every Android and iPhone size, the launch image (same in dark mode) and the store copies | **Full games of every kind played in Chromium; NOT device-tested** |
| 97 | **Duels when the rival leaves** (Dec 2026) — before the game, a rival who leaves ends the duel at once and one who loses connection gets 20s (`_wait_for_duel_rival()`); the other player gets an `ERROR`, which every released app answers by showing it and going Home. Nothing is charged until both are there. On the results the server sends `DUEL_RIVAL_LEFT`, plus an `ERROR` if a rematch was asked for, because older apps only know that one. The duel screen now reconnects like the lobby. **uvicorn reports a vanished connection as 1005, the same as a normal `ws.close()`:** always read room sockets through `_receive_text()`, which turns it into 1006, or lost players are treated as having left | **Done — NOT device-tested** |
| 98 | **Days in a row and sharing the daily challenge** (Dec 2026) — finishing the daily challenge on consecutive days (India time) builds a streak with a growing flame. The server counts it from `daily_results` (`supabase/09_daily_streak.sql`, needed before deploying) and pays `STREAK_BONUSES` in `services/daily.py` once: 25 coins at 3 days, 75 at 7, 300 at 30. The bonus comes as `streak_bonus`, on top of `coins_delta`, so the double-coins ad doesn't double it. It replaced the older any-game streak (Profile, Ranks, the ad saver on Home, up to four reminders a day). Older app versions still write that one to `leaderboard.daily_streak` and `last_played_date` and show it in Ranks; the server sets ended ones to 0 once a day (`clear_ended_streaks()`), because the app only corrects its own player's. Whoever misses one day sees 0 and can get the run back the next day, before playing, with an ad (`/daily/rescue-streak`, table `daily_rescues`); the missed day isn't counted. Say "days in a row", because in a game a streak is right answers in a row. `daily-reminder.js` keeps one reminder a day on the phone, at 6 pm, off until the player turns it on in Settings (still saved as `streak-notif`), and skips a day already played. `daily-share.js` draws the score as a picture on the phone and opens the share sheet; it shows which questions were right, never the questions. Android and iPhone need `@capacitor/filesystem` for that, and `ios/App/App/PrivacyInfo.xcprivacy` declares it to Apple. The shared link is `forgetrivia.online/get` (`web/get.html`), which sends phones to their store | **Full games played in Chromium; NOT device-tested** |
| 99 | **Friends leaderboard** (Dec 2026) — a Friends tab in Ranks, and an Everyone/Friends switch on the daily challenge, show how a player's friends did on it today and since Monday (India time). Every signed-in player has a private 8-character code; whoever gets it (typed, or as `https://www.forgetrivia.online/friend/CODE`, page `web/friend.html`) can ask, and the owner accepts. No search or suggestions, on purpose: Forge has teenagers. Opening a link never asks by itself. Removing or declining someone means they can't ask again, but the one who did it can ask them. Changing the code kills old links. Rules live in `supabase/10_friends.sql` (needed before deploying; the deploy checks for the table), the server side in `services/friends.py` and `routers/friends.py`, the app in `friends.js` and `screens/leaderboard.html`. `FRIENDS=false` in `deploy.yml` switches it off, and the app then hides the tab (404). `Invite.send()` is the shared share sheet | **Several players tested in Chromium against a real local database; NOT device-tested** |
| — | **iOS build submitted to App Store for review** | **Submitted — awaiting Apple review outcome** |
---

## 📱 iOS — LIVE on TestFlight (Internal Testing)

**Status: Apple Developer Program approved. Codemagic pipeline built and working end-to-end. First real build confirmed installable and functional on a real device (borrowed iPhone) via TestFlight Internal Testing.** Dev still has no Mac — Codemagic (cloud macOS CI) does all building/signing; the borrowed iPhone is used for Apple ID 2FA and TestFlight install-testing only, never for building. Work merged to `main` — `IOS_Setup` was temporary.

**Completed:**
- iOS platform added via `npx cap add ios` + `npx cap sync ios` — all 7 Capacitor plugins synced (Capacitor 7 / SPM-based, no CocoaPods)
- `codemagic.yaml` (repo root) + `forge/ios/register_plist.rb` written and working — registers `GoogleService-Info.plist` into the Xcode project's build target programmatically at CI time (no Mac/Xcode needed by hand)
- App Store Connect API key generated and wired into Codemagic's integration settings
- iOS App ID (`com.devsolanki.forge`) and app record created in App Store Connect
- AdMob iOS App ID in `Info.plist` (`GADApplicationIdentifier`)
- Google Sign-In iOS — fully working and device-tested (two real bugs found + fixed, see Decisions Log: missing `GIDClientID` key, and Supabase's Google provider not allow-listing the iOS Client ID)
- First signed build uploaded to TestFlight and installed via **Internal Testing** (chosen over External Testing specifically to skip Apple's review wait during active dev/test — External Testing still needs the Beta App Review Information fields filled in App Store Connect before it'll work, not yet done)

### Real requirements (cost + hardware honesty)
- **Apple Developer Program: $99/year, mandatory.** No workaround exists.
- **Codemagic free tier** (500 build min/month) — expected sufficient at current build frequency; reassess if it becomes a bottleneck.
- **A Mac is never touched directly** — Codemagic's cloud macOS runners do all compiling/signing. `npx cap add ios` and `npx cap sync ios` both run fine from the existing WSL/Windows setup, since they only generate/copy project template files, not compile anything.

### Plan, in order
1. ~~Enroll in Apple Developer Program~~ — **done, approved.**
2. ~~Add the iOS platform~~ — **done.**
3. **Per-plugin native iOS config — mostly done, two items still unverified:**
   - ~~`GoogleService-Info.plist` registration~~ — **done** via `register_plist.rb`.
   - ~~AdMob iOS App ID~~ — **done.**
   - ~~Google Sign-In iOS~~ — **done, device-tested working.**
   - ~~`@capawesome/capacitor-app-update`'s iOS no-op guard~~ — **confirmed by code inspection**: `app-update.js` explicitly checks `getPlatform() === 'ios'` and returns early before any Play Core–specific call, so this is a safe-by-construction no-op rather than something requiring a live exercise.
   - ~~`Info.plist` usage-description strings~~ — **audited, confirmed complete.** Checked against every native plugin in use (Browser, LocalNotifications, Firebase Messaging, Google Sign-In, AdMob). `NSUserTrackingUsageDescription` was the only real gap and was added as part of the ATT implementation (Milestone 82).
4. ~~Codemagic setup~~ — **done, working end-to-end.**
5. ~~First build → TestFlight~~ — **done**, confirmed working on the borrowed iPhone (launch, Google Sign-In, core Solo gameplay all verified).
6. **App Store submission** — **submitted, awaiting Apple review.** Age rating, App Privacy nutrition label, and full marketing copy (subtitle/keywords/promotional text/description/review notes) all completed. Screenshots were the last asset prepared before submission.
### Explicitly not decided yet
- Whether iOS ships with full feature parity on day one, or a reduced scope (e.g., AdMob mediation partners may have separate iOS SDK integration work not yet scoped) — decide once Phase 3-4 above are underway and the real plugin-by-plugin iOS gap list is known.
- Pricing/monetization parity — Apple's 30% IAP cut (if ever adding IAP) vs Android's Play Billing terms differ; not relevant yet since Forge has no IAP, only AdMob, but worth remembering if that changes.

### Known gaps — non-blocking, can close post-launch
- `SKAdNetworkItems` in `Info.plist` currently only lists AdMob's own baseline set — Unity Ads and (once approved) AppLovin MAX each publish their own SKAdNetwork IDs for iOS attribution that haven't been added yet. Ads will still serve without these; this only affects Apple's ad-attribution measurement accuracy. Did not block submission — worth adding in a fast-follow update once live.
---

## Decisions Log & Known Issues (appended this session)

- **Question bank (December 2026):** AI-written questions are saved in Supabase and reused, so the AI is paid only for new topics or players who have used up the saved questions. `LiveQuiz` in `ai.py` asks `bank.py` first and streams only what is missing. The AI's first line names the topic, so "ipl" and "IPL cricket" share questions. One report pulls a question. The rules live in `supabase/07_question_bank.sql`. Quick Picks and duels don't use it; tickets work as before.
- **Balances live in the database, server-only (December 2026):** `player_wallets` holds the real coins, trophies, tickets, power-ups and daily allowances; only the backend's secret key can touch it. Change balances only through `profiles.update()`. The `leaderboard` row is a copy kept by database triggers, which also overrule any numbers an app writes there and pay the daily reward. See `supabase/README.md`. Cloud Run runs exactly one instance because rooms are in memory.
- **Duel Phase 2 shipped ahead of Phase 1 stabilizing (July 2026, deliberate):** User chose to build Sync 1v1 Duel now (credits expiring). Key architecture: per-instance in-memory matchmaking queue (`duels.py` — same trust model as rooms, needs max-instances 1), matchmaking WS hands off to the normal room WS, all duel state on the Room model, client-driven `retry_match` polling (no server timers). Anti-abuse: same-IP matches blocked (basic guard only — two devices on different networks can still farm; revisit if real abuse appears). Bot fallback is explicitly unranked: no entry fee, no trophies, 5-coin win consolation — so trophies stay a pure human-vs-human signal.
- **Lucky Draw prize roll is server-side by design:** the client never picks or claims a prize — `/lucky-draw/spin` rolls, applies, and returns `segment_index`; the wheel animation just lands there. Prize is committed before the animation starts, so a mid-spin app kill can't lose it. Daily gate + respin gate are date fields inside the backend profile store (same pattern as ticket daily counters). Ad respin is tap-driven per the standing ad rule.
- **⚠️ Milestones 58–60: backend integration-tested locally, NO device testing yet** — full local backend tests passed (Lucky Draw gates + prize distribution, duel matchmaking rules incl. same-IP block and coin check, bot duel end-to-end, human duel end-to-end with verified coin/trophy deltas). Frontend screens (duel.html, lucky-draw.html, results duel branch) have NOT been run in a browser or on device. MUST be tested on a real device via USB before any release, per standing rule. Three bugs were found and fixed during local testing: missing httpx dep in venv (dev-only), duel queue router had to register before the generic room WS route, and duels could offer 'General Knowledge' (0 questions in bank) — now filtered via bank_topics_with_questions(13).

- **Duel same-IP test bypass (July 2026):** `DUEL_ALLOW_SAME_IP=1` env var in `duels.py` skips the same-IP matchmaking guard so two devices on one home network can duel each other during testing. **MUST stay unset in production** — leaving it on re-opens the self-farm coin exploit the guard exists for. Also this session: duel-exit interstitial on results HOME tap, Lucky Draw ad-respin moved from once/day to 1hr cooldown (`last_lucky_respin_at` timestamp replaces `lucky_respin_used_date` — economy change, wants Internal Testing), duel Q10 freeze fixed (blocking Supabase streak call + `isQuickPickTopic` ReferenceError), topic-spin race fixed, DUEL_PLAYER_ANSWERED "LOCKED IN" cue + live VS score banner added.
- **Ad-flow race condition (July 2026):** A background 5-second `setTimeout` check running independently of user taps caused two ad systems to fire near-simultaneously — watching a 2X Coins ad could grant a ticket reward instead. Root-caused and fixed by removing all background ad timers entirely; every ad-related action is now triggered directly by a tap, making the collision structurally impossible rather than just less likely. **Lesson: any ad/reward flow with real economic stakes should be tap-driven only — background timers checking "should an ad fire now" independent of user action are a recurring source of this exact class of bug.**
- **RewardedInterstitial underperformed with real users:** Built correctly, plugin methods verified, worked technically — but real analytics showed players didn't understand/engage with the auto-show format, and tickets were already abundant via other sources. Swapped to plain Interstitial for the Custom Topic decline flow. Code kept intact and dormant rather than deleted, in case a higher-value reward makes it worth reviving later. **Lesson: a format performing well in AdMob's own marketing material doesn't guarantee it fits a specific app's specific reward economy — verify against real usage before assuming a "better" format is actually better for you.**
- **Auth-staleness error messages were being silently discarded (round 2):** `syncProfile`, `syncTickets`, `grantDailyRewardTickets`, `grantBonusGeneration` all threw hardcoded generic strings instead of the real backend error text, breaking `_isAuthError()`'s string-matching for those specific calls. Fixed by making all `API.*` methods surface `await r.text()`. **Lesson: when building error-detection logic that pattern-matches on error message content, audit every call site that could produce that error — a single swallowed/generic message anywhere in the chain silently breaks detection for that path only, which is easy to miss since other paths keep working fine.**
- **India eCPM is structurally low, confirmed via real data + industry benchmarks:** Observed ~$0.92 eCPM against a mostly-India user base is normal and expected — India (along with Brazil, Philippines, Indonesia) sits consistently multiple times lower than US/UK/Australia/South Korea across every ad format. Not a technical misconfiguration. Low show rate (~22%) is explained by the preload-everywhere architecture (every ad format preloads proactively; most sessions don't hit every trigger condition) and is unrelated to eCPM — a request that never becomes an impression simply doesn't enter the eCPM calculation.
- **eCPM optimization is low-leverage at current scale:** Revenue ≈ users × sessions × ads-watched × eCPM. With near-zero real users, the eCPM term is the smallest lever available — doubling it moves absolute revenue by cents. Growth/distribution is the actual current bottleneck, not ad tuning or mediation (mediation itself was evaluated and deferred for the same reason — needs real traffic volume to pay off at all).
- **Marketing channel mismatch identified:** LinkedIn (professional audience, not gamers), static Instagram posts (algorithmically suppressed without existing engagement), Discord indie-dev groups (developers, not target players) all yielded near-zero conversion — not a signal the app itself is unappealing. Reframed toward channels with actual audience overlap: short gameplay clips over announcement posts, direct WhatsApp/Telegram sharing into existing social graphs (likely highest-leverage given current network), and free Play Store ASO.
- **In-App Update bootstrapping gap:** The Play Core update-checking code can only detect/prompt updates on devices where it's already running — meaning the very first release that ships this feature cannot force-update anyone, since no prior build has the listener. Must wait for version-distribution data to confirm broad adoption of a build containing this feature before ever using priority 4–5 for real on a future release.
- **In-App Update was not actually blocking (found + fixed):** the original `performImmediateUpdate()` call treated a player tapping Android's back button as just a caught exception, logged and ignored — nothing stopped them from continuing to use the old build. Google's Play Core immediate-update flow only *requests* the block; the app is responsible for verifying it actually completed and enforcing a real stop otherwise. Fixed with a re-check-after-cancel + genuine non-dismissible full-screen overlay, also re-checked on every `resume`, not just cold boot. **Lesson: any "blocking" native flow (update, permission, paywall) needs the app to verify the outcome, not just fire the request and assume compliance.**
- **Localhost-tested backend features shipped to Internal Testing without a real deploy (found + fixed):** Duel Phase 2 and Lucky Draw were built and tested entirely against a local `uvicorn` backend on a feature branch, then a signed `.aab` was built from that same branch and uploaded to Internal Testing. Since local testing only proves the code is correct — never that it reached the actual Cloud Run service — the deployed app was calling backend routes (`/ws/duel/queue`, `/lucky-draw/*`) that didn't exist yet in production. Fixed by merging to `main` (which correctly triggered the GitHub Actions backend deploy) and rebuilding the `.aab` from `main` afterward. **Lesson, same shape as the earlier Challenge Mode branch/deploy mismatch this session: always confirm a backend-touching feature has an actual green production deploy before building and shipping the native app that depends on it — "works on localhost" and "works in the shipped app" are proving two completely different things.**
- **Power-up pricing was anchored wrong:** original prices (25-40 coins) sat above the Generation Ticket's 25-coin reference price despite being single-round consumable effects with far less lasting value than a full AI-generated quiz. Repriced below the ticket, scaled by real in-game impact rather than round numbers. **Lesson: every new priced item needs to be checked against the existing economy's anchor price(s), not priced in isolation.**
- **The ~1hr forced re-auth problem — full incident writeup (July 2026):** Google ID tokens expire in ~1hr; the installed native plugin (`@capawesome/capacitor-google-sign-in@0.1.2`) has NO silent-refresh method — confirmed by reading its actual type definitions, not assumed. Three approaches were tried in order:
  1. **Proactive `plugin.signIn()` on a timer/resume hook** — caused a real production incident: `signIn()` can show a genuine interactive account picker, and calling it unprompted in the background created a repeating popup loop that made the app briefly unplayable. Reverted immediately.
  2. **Server-side Google OAuth refresh-token exchange** (`serverAuthCode` → backend exchange → stored refresh token → `/auth/refresh` endpoint) — technically implemented correctly and confirmed working via direct `curl` testing, but **Google only issues a `refresh_token` on a user's very first-ever authorization grant** for a given client+account pair. Since the test account had been through repeated sign-in/sign-out cycles during debugging, Google stopped issuing new refresh tokens on subsequent grants — even forced fresh re-logins didn't get a new one. This made the approach fundamentally untestable/unreliable for any previously-authorized account, which in production is every existing user. Fully abandoned; `google_auth.py` and the `/auth/exchange-code` + `/auth/refresh` endpoints were deleted.
  3. **Supabase Auth (`signInWithIdToken`) — the actual fix, now live.** Supabase issues and silently refreshes its OWN long-lived session, independent of Google's refresh-token quirks entirely. The Google ID token is only ever used once, to bootstrap the Supabase session; native Google Sign-In UI is never touched again afterward for refresh purposes.
  **Two real bugs surfaced building #3, both fixed:** (a) the backend's `_verify_google_token()` was initially written to verify Supabase's JWT using `HS256` with the dashboard's "Legacy JWT Secret" — this silently failed every single Bearer-gated call (401 on everything: Shop, Daily Reward, Lucky Draw, ticket sync) because the project's tokens were actually signed with **ES256 asymmetric keys**, discoverable only by decoding a real token's header (`alg` field) rather than trusting the dashboard label. Fixed via `PyJWKClient` fetching Supabase's public JWKS endpoint. (b) Shop's power-up loader had no recovery path on an auth error — stuck permanently on "LOADING…" with no retry.
  **Lesson, the big one:** when an external system's exact behavior/capability is uncertain (a plugin's real methods, a token's actual signing algorithm, whether a refresh grant will be reissued), get empirical proof from a real, live artifact (decode the actual token, read the actual type defs, run the actual curl call) BEFORE writing verification/integration code against an assumption — twice in this saga, code was written against a plausible-but-wrong assumption, and both times the fix was to actually look at the real data first. This is now the standing practice for any future auth/token work.
- **Tutorial overlay z-index bug (found + fixed):** the guided-lobby tutorial only elevated the real target element above the dim overlay on its FINAL step (`btn-start-classic`) — every earlier step (including the topic input) sat visually highlighted but functionally UNDERNEATH the dim layer, so tapping/typing on it just advanced the tutorial step instead of interacting with the real element. Fixed by raising every step's target, not just the last one, and generalizing the cleanup to un-raise whichever element the current step raised (was hardcoded to one selector). **Lesson: an overlay highlighting a "live" interactive element (vs. a purely illustrative one) must always raise that real element's z-index — treating the last step as a special case and forgetting earlier ones is an easy, easy-to-miss mistake.**
- **WKWebView `contentInset: "automatic"` was silently shrinking the whole iOS UI:** the default Capacitor iOS setting lets WKWebView auto-inset/scale content to dodge the safe area on its own, which is what made every screen look small on iPhone despite CSS being identical to Android. Fixed by setting `contentInset: "never"` in `capacitor.config.json` (true edge-to-edge rendering) and taking over safe-area handling entirely with `env(safe-area-inset-*)` CSS vars + `viewport-fit=cover`, plus a hand-tuned `zoom: 1.15` to correct WKWebView's genuinely smaller default text/UI rendering versus Chrome WebView at the same px values. **Lesson: a native WebView's own "helpful" auto-adjustment (content insetting, zoom, safe-area compensation) can silently fight hand-written responsive CSS — when a layout looks subtly wrong on one platform only, check the native wrapper's own config defaults before assuming it's a CSS bug.**
- **WebKit `position: fixed` inside a `zoom`-scaled ancestor is unreliable (confirmed twice this session):** first surfaced in the Lobby tutorial overlay after the `zoom` fix above was applied — WebKit computes fixed-position coordinates relative to the zoomed container rather than the true viewport for elements nested inside it. The Home screen's tour never hit this because it builds its overlay elements fresh and appends them directly to `document.body`; the Lobby tutorial's elements were static HTML sitting inside the now-zoomed `#screen-lobby`. Fixed by reparenting to `document.body` on first paint, matching the working pattern, plus a double-`requestAnimationFrame` wait before measuring so the zoomed layout has settled. **Lesson: any UI that measures `getBoundingClientRect()` and renders as `position: fixed` must live outside every zoomed/transformed ancestor, not just "work like the other one that already does" — the two overlays looked structurally similar but only one followed that rule.**
- **ATT false-negative on first test was a stale-build issue, not a code bug:** the pre-explainer modal closed correctly on "Continue" but no native system tracking prompt appeared at all. Root cause was almost certainly a build/cache mismatch — if `NSUserTrackingUsageDescription` isn't present in the actual compiled binary at call time, iOS silently resolves `requestTrackingAuthorization()` as `.denied` with zero UI, no error, no crash. Added a temporary debug toast surfacing the real returned status string, confirmed working correctly after a genuinely fresh delete-and-reinstall from a new Codemagic build off the latest commit; debug toast removed afterward. **Lesson: when a native permission call "does nothing," always rule out stale-binary/cache state via a full uninstall–reinstall before debugging the JS logic — TestFlight/Capacitor builds are especially prone to this since old Info.plist values can persist across an "install over" rather than clean reinstall.**
- **Leaderboard blank-screen bug — root cause confirmed as an incomplete Supabase RLS policy set:** the `leaderboard` table's existing policies (predating the tracked migrations, never fully documented) permitted row-scoped upserts but had no explicit public SELECT policy, so the ranked-list query used by `leaderboard.html` silently returned zero rows while a signed-in player's own row/rank continued to display correctly via the row-scoped `.eq('google_id', ...)` reads in `supabase-client.js`. The asymmetry ("my data updates, the list is blank") was the key diagnostic signal. Fixed via an additive-only migration (`leaderboard_public_read` SELECT policy, `using (true)`) — does not touch or weaken any existing write policy. **Lesson: "my own data works but the aggregate/list view doesn't" is a strong, specific signature of missing SELECT-scope RLS, distinct from a general connectivity or auth failure — worth checking first before assuming a client-side bug.**
- **Tutorial power-ups were never real server grants, which is why the honest fix required a bigger change than expected:** the original tutorial demo power-ups existed only as client-side `State.user.powerups` numbers with no backing profile entry, so there was structurally no way to safely compute "which 2 options are wrong" — the server is the only place `correct_index` is known pre-reveal, by design (anti-cheat). Patching the client-side guess repeatedly could only ever reduce the odds of hiding the correct answer, never eliminate it. Real fix routed the tutorial demo through the actual `use_powerup` WebSocket action with a `tutorial_demo` flag, so the server computes it exactly like a paid use, just free and gated off after onboarding completes. **Lesson: when a demo/preview feature needs to *feel* identical to the real thing, route it through the same authoritative path with a bypass flag rather than re-simulating the real thing's logic client-side — the two will always drift, and here the drift was a correctness bug, not just a cosmetic one.**
- **⚠️ OPEN BUG (root cause found on iOS testing, fix not yet applied) — Home mode-highlight tour loops `State._inTutorial` after tutorial completion:** the tour (Ranks→Shop→Create→Team→Duel→tap Solo) is triggered via the `forge_show_mode_highlight` flag from TWO places — `tutorial-intro.html`'s `_tutProceed()` (its real, intended entry point, where tapping Solo sets `State._inTutorial = true` and hands off into the guided game) AND `tutorial-summary.html`'s `_tsumMarkCompleted()` (fires again right after the guided game ends). The second trigger re-shows the same tour; tapping Solo in it sets `_inTutorial = true` a second time, with nothing to ever set it back false outside `_tutFinishGame()`. Any later Solo game — including a real custom-topic game — then incorrectly routes through `_tutFinishGame()` → tutorial-summary instead of results, and re-sets the flag again, looping until the app is force-closed (resets in-memory `State`). **Fix: remove the `forge_show_mode_highlight` flag-set from `_tsumMarkCompleted()` — the tour should only ever fire from its one real entry point in `tutorial-intro.html`.**
- **⚠️ OPEN BUG (root cause found on iOS testing, fix not yet applied) — Tutorial demo 50/50 can hide the correct answer:** `puUse()`'s tutorial-only demo path simulates 50/50 using `State.currentQ.correct_index` — but the server deliberately never includes `correct_index` in the live `QUESTION` broadcast for ANY mode (anti-cheat, see `websocket.py`), only in `ANSWER_REVEAL`. So the demo's "exclude the correct answer" filter runs against `undefined`, picking 2 fully random options — sometimes the real correct one. `_onPowerup5050()`'s "defense in depth" filter is also silently broken: `Number(undefined)` is `NaN`, and `idx !== NaN` is always `true`, so it never actually filters anything. **Fix: since the tutorial reward is a flat grant (not score-based), there's no real stake in tutorial correctness — stop the demo path from touching real option buttons at all (a toast explaining the mechanic instead), and separately fix `_onPowerup5050()`'s comparison to only filter when `correct_index` is a real known integer (`Number.isInteger()` check).**
- **⚠️ OPEN BUG (reported on iOS testing, root cause NOT yet confirmed) — Leaderboard screen sometimes shows fully blank instead of data or an error state**, after finishing a game and navigating to it. `_lbLoad()`'s existing try/catch should surface `'FAILED TO LOAD'` on any thrown error, so a truly blank screen suggests either an exception outside that try block, or a hang inside `waitForSupabase()`/`_initSupabase()`. Not yet reproduced with visible error output — next step: capture via wireless `adb logcat` (already set up from Unity Ads debugging) or a temporary on-screen `Toast.error(e.message)` fallback.
- (All `lbUpsertPlayer`, `.single()` vs `.maybeSingle()`, Gradle/AGP, and Play Store questionnaire lessons from prior sessions remain valid and unchanged — see earlier CLAUDE.md revisions if needed for full detail, condensed here for length.)
- **Backend libraries:** `pyjwt[crypto]`, `PyJWKClient` (for Supabase ES256 JWT verification), `anthropic` (Claude API), `httpx` (Supabase), Firebase Admin SDK (FCM)

---

## Implementation Guidelines

1. **This is a live product with real users and real ad revenue — treat every economy/auth/backend/ad change as a compatibility and revenue risk, not just a feature to ship.**
2. **Ad-adjacent flows must be tap-driven, never background-timer-driven** — this was a real, shipped bug this session. Any new ad trigger design should default to "fires only from a direct user action."
3. **Code standards:** Self-documenting code with Python typing and descriptive docstrings.
4. **Economy integrity:** File-backed backend state is runtime truth; Supabase mirrors display data through explicit, awaited sync paths with real error surfacing — never a swallowed generic error string.
5. **$0 infrastructure by default** — AdMob revenue and Firebase Analytics (free tier) are the exceptions; any future paid tooling (mediation, OTA hosting) needs a deliberate cost/benefit pass, not a casual add.
6. **Verify third-party plugin capabilities against actual `node_modules` type definitions before building around them.**
7. **Test on a real device via USB debug before any production/Internal Testing release**, especially for anything touching AdMob, Firebase, WebSockets, or auth.
8. **Growth is the current bottleneck, not features.** New feature work should be evaluated against "does this help distribution/virality" before "is this fun to build".
9. **Database protection:** Keep RLS active on Supabase tables.
10. **Context maintenance:** Update `CLAUDE.md` after major milestones.
11. **Device operations:** Windows PowerShell for native terminal commands; WSL for Node/npm/Python only.