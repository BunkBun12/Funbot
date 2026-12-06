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
