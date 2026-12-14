# Little Bear Discord Bot — RTX 5070 India Price Tracker & 2027 AI/ML Job Alerts

A lightweight, single-process `discord.py` bot designed to run comfortably within **512 MB RAM** (such as [Wispbyte](https://wispbyte.com/) free tier), combining two automated features:

1. **RTX 5070 Desktop GPU Price Tracker (India):** Scrapes 10 trusted Indian PC hardware stores twice daily (at configurable IST times) and posts the **5 lowest in-stock prices** with direct store links, price-drop alerts, and historical lows.
2. **2027 AI/ML & SWE Job Alerts:** Monitors reputable company career boards (Greenhouse, Lever, Ashby) and curated 2027-batch/remote tech boards for **Intern-to-FTE (PPO)**, **Full-Time**, and **paid 2027-batch Internships** tailored for B.Tech CSE (AI/ML) students graduating in May 2027, with SQLite deduplication so the same job is never posted twice.

---

## Architecture & Hosting Notes
- **Lightweight HTTP Scraping:** Uses `curl_cffi` (Chrome TLS impersonation) + `aiohttp` + `BeautifulSoup`/`lxml` instead of headless browsers (Playwright/Selenium), keeping typical RAM usage around **100–120 MB** on Wispbyte's 512 MB container.
- **Zero External Database:** Uses local SQLite (`data/bot.db`) for per-server settings, GPU price history, and seen job deduplication.
- **Single-Process Compliant:** Both schedulers run inside one `discord.py` process (`bot.py`), respecting Wispbyte's 1-bot-per-server fair-use policy.

---

## Monitored Indian Hardware Stores (RTX 5070)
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

> Filters strictly for **RTX 5070 desktop GPUs** (excludes `5070 Ti`, laptops, prebuilt PCs, waterblocks, cables, and out-of-stock listings).

---

## Monitored Job Sources (2027 AI/ML & SWE)
- **Greenhouse:** Razorpay, BrowserStack, Postman, Groww, PhonePe, Meesho, CRED, Swiggy, Stripe, Databricks, Anthropic, Scale AI, Rubrik, GitLab, Coinbase
- **Lever:** Sarvam AI, Krutrim, Observe.AI, Hevo Data, Sprinto, Uniphore, Yellow.ai, Plum, Jupiter, Ather Energy
- **Ashby:** OpenAI, Cohere, Replit, ElevenLabs, Runway, Modal, Composio
- **2027-Batch & Curated Boards:** Unstop (official JSON API), CareersAt.Tech, Remotive, WeWorkRemotely

> Filters for **AI, ML, Deep Learning, Data Science, NLP, Computer Vision, GenAI, LLM, Python, SDE/Backend/Full-Stack** roles in **India** or **Remote/Worldwide**, excluding senior (`Senior`, `Staff`, `Lead`, `3+ years`) and unpaid/non-tech listings. Displays stipend/CTC when provided.

---

## Slash Commands (14 Total)

### General
| Command | Permission | Description |
|---|---|---|
| `/ping` | Everyone | Check bot latency, uptime, and scheduler status |

### RTX 5070 Price Tracker
| Command | Permission | Description |
|---|---|---|
| `/prices` | Everyone | Scrape all 10 stores right now and show the 5 lowest in-stock RTX 5070 prices |
| `/set-channel <channel>` | Manage Server | Set the channel for automatic twice-daily price updates |
| `/set-times <time1> <time2>` | Manage Server | Set the 2 daily check times in 24h `HH:MM` IST (e.g. `09:00` and `21:00`) |
| `/toggle-auto <enabled>` | Manage Server | Pause or resume automatic twice-daily price posts |
| `/set-alert <max_price_inr> [role]` | Manage Server | Set an INR target price alert with optional role ping (`0` to clear) |
| `/status` | Everyone | View current channel, schedule, next check time, and alert threshold |
| `/stores` | Everyone | View monitored Indian stores and their status from the last scrape |
| `/history` | Everyone | View the all-time lowest and recent recorded RTX 5070 prices |

### AI/ML 2027 Job Alerts
| Command | Permission | Description |
|---|---|---|
| `/job-setup <channel> [interval_hours] [ping_role]` | Manage Server | Set the job alerts channel, check interval (`1–24h`, default `6h`), and optional role ping |
| `/jobs-now [query]` | Everyone | Fetch matching AI/ML & SWE roles right now (optional keyword like `genai`, `llm`, `python`) |
| `/job-toggle <enabled>` | Manage Server | Pause or resume automatic job alerts |
| `/job-status` | Everyone | View current job alert channel, interval, and total tracked jobs |
| `/job-sources` | Everyone | View monitored job sources and their last fetch status |

---

## Project Structure
```text
├── bot.py                 # Entry point, Discord slash commands, and background schedulers
├── storage.py             # SQLite persistence (guild configs, price history, seen jobs)
├── scrapers/              # Indian hardware store scrapers & GPU relevance filter
│   ├── base.py
│   ├── stores.py
│   └── runner.py
├── jobs/                  # Reputable ATS/job board fetchers & 2027 AI/ML filter
│   ├── base.py
│   ├── sources.py
│   └── runner.py
├── tests/                 # Unit tests (unittest)
├── requirements.txt       # Dependencies for Wispbyte / pip
├── pyproject.toml         # Project metadata
├── .python-version        # Pinned Python 3.12 for uv
└── .env.example           # Environment variable template
```

---

## Local Setup & Testing (with `uv`)
```bash
uv venv --python 3.12
uv pip install -r requirements.txt
cp .env.example .env       # add your DISCORD_TOKEN
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python bot.py
```

---

## Deploying on Wispbyte (Free Tier)
1. **Discord Developer Portal:**
   - Create an application → **Bot** → **Reset Token** and copy your Bot Token.
   - Under **OAuth2 → URL Generator**, select `bot` and `applications.commands`, grant `Send Messages`, `Embed Links`, and `View Channel`, then invite the bot to your server.
2. **Wispbyte Configuration:**
   - Upload the repo files (or set **Git Repo Address** to `https://github.com/ImpulseSID/LittleBearDiscordBot.git` in **Configuration → Startup**).
   - Set **App py file** to `bot.py` and keep `User Uploaded Files` off so Wispbyte installs `requirements.txt` automatically.
   - Add `DISCORD_TOKEN` (and optional `BOT_TIMEZONE=Asia/Kolkata`, `DB_PATH=data/bot.db`, `DEFAULT_TIME_1=09:00`, `DEFAULT_TIME_2=21:00`) under **Configuration → Environment** (`/.env`).
3. **Start & Configure in Discord:**
   - Start the server, then run `/set-channel`, `/set-times`, `/prices`, `/job-setup`, and `/jobs-now` in Discord.
