<div align="center">

<img src="forge/assets/icon.png" width="96" alt="Forge app icon">

# Forge: AI Trivia Showdown

**Type any topic, get a quiz written by AI, and play it live against your friends.**

Forge is a real-time multiplayer quiz game for Android and iPhone.

[**Google Play**](https://play.google.com/store/apps/details?id=com.devsolanki.forge) · [**App Store**](https://apps.apple.com/app/id6798197821) · [**Website**](https://forgetrivia.online)

<img src="docs/images/home.webp" width="16%" alt="Home screen with illustrated topic covers"> <img src="docs/images/lobby.webp" width="16%" alt="Room with a code, an invite button and four players"> <img src="docs/images/question.webp" width="16%" alt="A question with a countdown and four answer blocks with faces"> <img src="docs/images/results.webp" width="16%" alt="Results screen showing first place and the final scores"> <img src="docs/images/duel.webp" width="16%" alt="The one-on-one duel screen"> <img src="docs/images/daily.webp" width="16%" alt="Daily Challenge with the day's best scores">

</div>

## What you can do

- **Play any topic.** Claude writes ten questions on whatever you type, or you pick from ten ready-made topics.
- **Play your way.** Solo, a room of friends, teams, or a ranked 1v1 duel with matchmaking.
- **Join in seconds.** Share a four-character code or an invite link.
- **Use power-ups.** 50/50, extra time and double points, plus stealing time from your opponent in a duel.
- **Come back for the Daily Challenge.** Ten questions a day, the same for everyone, with one try and a board of the day's best scores.
- **Keep your progress.** Coins, trophies, daily rewards and a global leaderboard, with Google or Apple sign-in.

## How it's built

```mermaid
flowchart LR
    App["Android and iPhone app<br/>JavaScript + Capacitor"]
    API["Game server<br/>FastAPI on Cloud Run"]
    AI["Claude Haiku 5.5"]
    DB[("Supabase Postgres<br/>balances, question bank")]
    App <-->|"WebSocket: live game<br/>HTTPS: rooms, shop, rewards"| API
    App -->|"sign-in, leaderboard"| DB
    API -->|"topic"| AI
    AI -->|"questions, streamed"| API
    API <--> DB
```

| Part | Tools |
| --- | --- |
| App | HTML, CSS and plain JavaScript, packaged for both stores with Capacitor |
| Server | Python, FastAPI, WebSockets, Docker, Google Cloud Run |
| Data and sign-in | Supabase (Postgres, Auth, row-level security) |
| AI | Claude Haiku 5.5 through the Anthropic API |
| Builds and deploys | GitHub Actions for the server, Codemagic for iPhone |
| Ads, analytics, crash reports and notifications | AdMob, Firebase |

## The AI part

Waiting for a model to write ten questions would hold up a live game, and paying for every quiz would get expensive. Most of the design comes from those two problems.

**The game starts on the first question.** The server reads Claude's reply as it streams, one question per line, and starts the game once the first one is ready. The rest are written while people play. Over 20 test quizzes, the first question typically took 0.8 seconds and all ten took 5.

**Questions are saved and reused.** Every AI question goes into a question bank. The next quiz on that topic uses saved questions first and asks Claude only for the missing ones.

```mermaid
flowchart LR
    T["Player types a topic"] --> B{"Enough saved questions<br/>these players haven't had?"}
    B -->|Yes| G["Play"]
    B -->|"Not enough"| C["Claude names the topic,<br/>then writes what's missing"]
    C --> V["Check each question<br/>and shuffle its answers"]
    V --> G
    V --> S[("Question bank")]
    S -.-> B
```

- **Different wordings share one bank.** Claude names the topic first, so "ipl" and "IPL cricket" both become "Indian Premier League". In a test of 36 wordings of 18 topics, no two different topics were mixed up.
- **Signed-in players don't get repeats** until a topic holds 150 questions.
- **Bad questions leave quickly.** The server rejects ones that repeat an option or give away their own answer. One player report takes a question out of the bank.
- **The game survives an AI failure.** If a reply stalls, the server asks again for what's missing. If that fails too, ready-made questions finish the quiz.
- **It is made for teenagers.** The prompt turns down unsuitable topics, and the AI never receives a player's name or ID.

It isn't perfect: a check of 200 generated questions found 5 clear mistakes. That is why the prompt puts accuracy first and players can report a question.

The code is in [`ai.py`](forge/backend/app/services/ai.py), [`bank.py`](forge/backend/app/services/bank.py) and [`07_question_bank.sql`](forge/supabase/07_question_bank.sql).

## Other engineering choices

- **The server decides what counts.** It scores answers, pays out coins and applies power-ups. Balances live in a table that only the server can change, so changing the numbers in the app does nothing.
- **Dropped connections are expected.** Players who lose signal get their seat back and catch up with the current question. If the host leaves the lobby, another player takes over.
- **One server, on purpose.** Live rooms are kept in memory, which is simple and fast at today's size. Running more than one server would mean moving rooms to a shared store such as Redis.
- **Tested against a real database.** The backend has about 150 automated tests. Some run against real Postgres and PostgREST, the software Supabase uses.
- **Checked on the newest iPhone software.** Before an App Store submission, a cloud Mac opens the app on the latest iOS simulator, after a launch crash that older devices didn't show.
- **Backed up every night** to private storage, with a [written way to restore](forge/supabase/README.md#backups).

## Run it on your computer

You need Python 3.11 or newer. No API key or database is needed: ready-made topics work as they are, and custom topics need sign-in, which only works with the live services.

**1. Start the server**

```bash
cd forge/backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --port 8080
```

**2. Start the app** in a second terminal

```bash
cd forge/frontend/app
python -m http.server 5599
```

Open <http://localhost:5599/?target=app>. To try multiplayer, open a second browser window and join with the room code.

**Run the tests**

```bash
cd forge/backend
pip install pytest
python -m pytest
```

The tests that need Postgres and PostgREST are skipped if those aren't installed.

## Where things are

| Folder | What's inside |
| --- | --- |
| [`forge/frontend/app`](forge/frontend/app) | The mobile app |
| [`forge/frontend/web`](forge/frontend/web) | The website |
| [`forge/backend`](forge/backend) | The game server and its tests |
| [`forge/supabase`](forge/supabase) | Database tables, access rules and backups |
| [`forge/android`](forge/android), [`forge/ios`](forge/ios) | The Android and iPhone projects |
| [`forge/tools/art`](forge/tools/art) | The scripts that make the app icon and in-game icons |
| [`forge/tools/audio`](forge/tools/audio) | The script that generates the game's music and most of its sounds |

---

Made by [Dev Solanki](https://github.com/DevSolanki-works).
