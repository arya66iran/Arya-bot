# Arya Bot

A small Telegram bot that runs on GitHub Actions using scheduled polling. Messages may take up to several minutes to be processed.

## Setup

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. In this repository open **Settings → Secrets and variables → Actions**.
3. Add a repository secret named `TELEGRAM_BOT_TOKEN` and paste the token as its value.
4. Open **Actions → Arya Telegram Bot → Run workflow** to start the first run. Scheduled runs then happen about every five minutes.

Commands: `/start`, `/help`, `/time`.

Never put the bot token directly in source code or commit it to the repository.
