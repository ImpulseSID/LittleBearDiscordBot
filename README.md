# RTX 5070 India Price Tracker (Discord Bot)

A lightweight `discord.py` bot that scrapes popular, trusted Indian PC hardware stores for **RTX 5070 desktop GPU** prices, posts the **5 lowest in-stock prices** twice daily in a configured Discord channel, and supports slash commands for scheduling, instant checks, and price alerts.

## Monitored Indian Stores
1. **MDComputers** (`mdcomputers.in`)
2. **Vedant Computers** (`vedantcomputers.com`)
3. **PrimeABGB** (`primeabgb.com`)
4. **EliteHubs** (`elitehubs.com`)
5. **PCStudio** (`pcstudio.in`)
6. **Clarion Computers** (`clarioncomputers.in`)
7. **Vishal Peripherals** (`vishalperipherals.com`)
8. **ModxComputers** (`modxcomputers.com`)
9. **Computech Store** (`computechstore.in`)
10. **SCL Gaming** (`sclgaming.in`)

## Slash Commands
| Command | Permission | Description |
|---|---|---|
| `/ping` | Everyone | Check bot latency, uptime, and scheduler status |
| `/prices` | Everyone | Scrape all stores immediately and show the 5 lowest RTX 5070 prices |
| `/set-channel` | Manage Server | Set the channel for automatic twice-daily price posts |
| `/set-times` | Manage Server | Set the two daily check times in 24h `HH:MM` IST (e.g. `09:00` and `21:00`) |
| `/toggle-auto` | Manage Server | Pause or resume automatic daily posts |
| `/set-alert` | Manage Server | Set a target INR price (and optional role ping) for price drop alerts |
| `/status` | Everyone | View current channel, schedule, next check time, and alert threshold |
| `/stores` | Everyone | View monitored stores and their status from the last scrape |
| `/history` | Everyone | View the all-time lowest and recent recorded RTX 5070 prices |

## Deploying on Wispbyte (Free Tier)
1. **Create a Discord Bot** in the [Discord Developer Portal](https://discord.com/developers/applications):
   - Copy your Bot Token.
   - Under **OAuth2 → URL Generator**, select `bot` and `applications.commands`, then grant `Send Messages`, `Embed Links`, and `View Channel` permissions and invite the bot to your server.
2. **Create a Python Server on Wispbyte**:
   - Upload all files from this repository (`bot.py`, `storage.py`, `scrapers/`, `requirements.txt`).
   - Set the startup file to `bot.py`.
   - Wispbyte will install packages from `requirements.txt` automatically.
   - Add `DISCORD_TOKEN` in your `.env` file (copy `.env.example` to `.env`) or in the panel's environment variables.
3. **Configure in Discord**:
   - Run `/set-channel #your-channel`
   - Run `/set-times time1:09:00 time2:21:00`
   - Run `/prices` to test immediately!

## Local Testing (with `uv`)
```bash
uv venv --python 3.12
uv pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```
