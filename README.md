# PicWar

A weekly photo contest bot for the Telegram channel [@games_shots](https://t.me/games_shots).

## How it works

1. A participant sends one photo per week to the bot.
2. The photo waits for an administrator's approval.
3. Approved photos are posted to the channel with a voting button.
4. Each Telegram user has one vote per week. They may change their vote until the weekly contest ends.
5. The bot announces the most-voted photo after the week ends.

The bot runs on GitHub Actions scheduled polling. Updates can take up to about five minutes to be processed; this is not real-time hosting.

## Setup

1. Create the bot with [@BotFather](https://t.me/BotFather).
2. Add repository secret `TELEGRAM_BOT_TOKEN` with the bot token.
3. Add the bot to `@games_shots` as an administrator with permission to post messages.
4. Send `/id` to the bot from the Telegram account that will administer the contest.
5. Add repository secret `ADMIN_IDS` containing that numeric Telegram user ID. For multiple admins, separate IDs with commas.
6. Open **Actions → PicWar Telegram Bot → Run workflow** to start it. Scheduled runs occur about every five minutes.

## Admin commands

- `/pending` — show submitted photos awaiting review.
- Use the buttons under each pending photo to approve or reject it.
- `/id` — show your Telegram numeric user ID.

## Participant commands

- `/start` or `/help` — show contest instructions.
- Send a photo directly to the bot to enter the weekly contest.

Never put the bot token in source code or commit it to the repository.
