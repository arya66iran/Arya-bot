# PicWar

A weekly photo contest bot for the Telegram channel [@games_shots](https://t.me/games_shots).

## Participant features

- Send one photo per week for administrator review.
- Vote once per week; a vote can be moved to another photo before the contest closes.
- Users cannot vote for their own photo.
- `/me` — personal profile: submitted/published photos, received votes and weekly wins.
- `/top` — leaderboard, ordered by wins, votes and published photos.
- `/stats` — current contest statistics and votes per published photo.
- `/history` — archive of weekly winners.
- `/trend [photo_id]` — weekly vote-growth chart, optionally for one photo.
- Exact duplicate Telegram photos are rejected using Telegram's `file_unique_id`.
- Unusual vote bursts are flagged to administrators for review; a burst is a warning, not proof of fraud.
- A topic poll is posted automatically once per ISO week.
- The previous week's winner is selected and announced automatically by the scheduled run.
- Admin `/raffle` — one random draw among users with a published photo in the current week; the draw cannot be repeated for that week.

## Admin features

- `/admin` — inline administration panel.
- `/pending` — review submitted photos.
- Approve or reject submissions using the buttons under each photo.
- Admin panel shortcuts for pending submissions, contest statistics, leaderboard and manual result announcement.
- `/announce` — manually announce the current week's result.
- Admin panel includes vote trends and the weekly participant raffle.

The bot stores participant profiles, submissions, votes and weekly winner records in `state.json`. Existing submission and vote data are retained when the new version loads the state.

## Important limitations

- The Telegram Bot API does not provide a reliable view-count endpoint for channel posts. PicWar displays votes and contest statistics, not fabricated view counts.
- One vote per Telegram account is enforced. This cannot reliably prevent someone from using multiple Telegram accounts.
- The bot runs through GitHub Actions scheduled polling. Updates can take up to about five minutes to be processed; this is not real-time hosting.
- GitHub Actions usage is subject to the account's free-tier limits.

## Setup

1. Create the bot with [@BotFather](https://t.me/BotFather).
2. Add repository secret `TELEGRAM_BOT_TOKEN` with the bot token.
3. Add the bot to `@games_shots` as an administrator with permission to post messages.
4. Send `/id` to the bot from the Telegram account that will administer the contest.
5. Add repository secret `ADMIN_IDS` containing that numeric Telegram user ID. For multiple admins, separate IDs with commas.
6. Open **Actions → PicWar Telegram Bot → Run workflow** to start it. Scheduled runs occur about every five minutes.

Never put the bot token in source code or commit it to the repository.
