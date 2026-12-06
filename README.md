# 🎰 FunBot — Discord Activity & Economy Bot

A feature-packed Discord bot built with **Python (discord.py)** featuring interactive **Blackjack**, a persistent **Economy System**, casino games (**Slots**, **Coinflip**, **Dice**, **RPS**), and full **Slash Command (`/`)** integration with modern Discord UI Buttons and Embeds.

---

## 🌟 Features

### ♠️ Interactive Blackjack (`/blackjack`)
- **Interactive UI Buttons**: `Hit`, `Stand`, and `Double Down`.
- **Realistic Rules**: Dealer hits to soft 17, dynamic Aces (1 or 11), 3:2 payout for natural Blackjack.
- **Visuals**: Beautiful embeds displaying card hands (e.g. `[K♠] [7♥]`) with real-time score calculation.
- **Safety**: Only the game initiator can interact with their table; 60s timeout handling with automatic stand / forfeit.

### 🪙 Economy System
- **Persistent SQLite Storage**: Balances, win/loss stats, and daily reward streaks are saved automatically.
- **Starting Bonus**: Every new player receives **1,000 chips** automatically.
- **Commands**:
  - `/balance [member]` — View balance, win/loss record, and win rate.
  - `/daily` — Claim 250 - 500 bonus chips every 24 hours.
  - `/give <member> <amount>` — Safely send chips to other members.
  - `/leaderboard` — Displays the server's top 10 richest players with medals (🥇, 🥈, 🥉).

### 🎲 Extra Casino & Mini-Games
- `/slots <bet>` — 3-reel slot machine with custom payout multipliers (up to 25x for 7️⃣ 7️⃣ 7️⃣!).
- `/coinflip <heads/tails> <bet>` — 50/50 flip to double your wager.
- `/dice <bet>` — Roll two dice against the bot.
- `/rps <rock/paper/scissors> [bet]` — Rock, Paper, Scissors with optional chips on the line.

### ℹ️ Utility
- `/help` — Interactive command catalog and beginner guide.
- `/ping` — Live bot latency measurement.
- `/info` — Bot runtime information.

---

## 🚀 Quick Setup Guide

### 1. Create a Discord Bot & Get Your Token
1. Go to the [Discord Developer Portal](https://discord.com/developers/applications).
2. Click **New Application**, give it a name (e.g. `FunBot`), and click **Create**.
3. In the left sidebar, navigate to **Bot**:
   - Click **Reset Token** (or **Copy Token**) to copy your bot token.
4. *(Optional but recommended for instant slash commands)*:
   - In Discord, enable **Developer Mode** (User Settings > Advanced > Developer Mode).
   - Right-click your Discord server and click **Copy Server ID**.
5. Invite the bot to your server:
   - In Developer Portal, go to **OAuth2 > URL Generator**.
   - Under **Scopes**, check:
     - `bot`
     - `applications.commands`
   - Under **Bot Permissions**, check:
     - `Send Messages`
     - `Embed Links`
     - `Read Message History`
     - `Use External Emojis`
   - Copy the generated URL at the bottom, paste it in your browser, and select your server.

---

### 2. Configure Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Open `.env` and fill in your token:
```env
DISCORD_TOKEN=your_actual_bot_token_here
# Optional: Paste your Server ID here for instant slash command registration!
DEV_GUILD_ID=
```

---

### 3. Run the Bot

Run the bot using the virtual environment:
```bash
source .venv/bin/activate
python main.py
```

---

## 📁 Project Architecture

```
funbot/
├── .env                  # Bot token & server ID configuration
├── .gitignore            # Git ignore list
├── requirements.txt      # Python dependencies
├── main.py               # Bot entry point & slash command synchronization
├── economy.db            # SQLite database (auto-created on first launch)
├── database/
│   ├── __init__.py
│   └── db.py             # Async SQLite wrapper (balances, transfers, leaderboard)
└── cogs/
    ├── __init__.py
    ├── blackjack.py      # Interactive Blackjack with discord.ui.View buttons
    ├── economy.py        # /balance, /daily, /give, /leaderboard
    ├── fun.py            # /slots, /coinflip, /dice, /rps
    └── general.py        # /help, /ping, /info
```
