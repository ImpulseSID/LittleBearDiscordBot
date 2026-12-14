"""Discord bot for tracking RTX 5070 desktop GPU prices across Indian hardware stores."""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

from jobs import JobListing, JobScrapeSummary, fetch_all_jobs, get_job_source_names
from scrapers import ScrapeSummary, fetch_all_stores, get_store_names
from storage import GuildConfig, JobConfig, Storage, validate_time_str

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("rtx5070-bot")

BOT_TZ_NAME = os.getenv("BOT_TIMEZONE", "Asia/Kolkata")
BOT_TZ = ZoneInfo(BOT_TZ_NAME)


def format_inr(amount: int) -> str:
    """Format an integer in Indian Rupee grouping (e.g., 1,23,456 -> ₹1,23,456)."""
    s = str(amount)
    if len(s) <= 3:
        return f"₹{s}"
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return "₹" + ",".join(reversed(groups)) + "," + last3


def build_prices_embed(
    summary: ScrapeSummary,
    title: str = "Lowest 5 RTX 5070 Desktop GPU Prices (India)",
    alert_price: Optional[int] = None,
) -> discord.Embed:
    """Create a rich Discord embed for the top 5 lowest RTX 5070 listings."""
    now_ist = datetime.now(BOT_TZ).strftime("%d %b %Y, %I:%M %p IST")
    if summary.top_listings:
        color = discord.Color.green()
        if alert_price and summary.top_listings[0].price_inr <= alert_price:
            color = discord.Color.gold()
        embed = discord.Embed(
            title=title,
            description=f"Checked {len(summary.store_results)} trusted Indian hardware stores • {now_ist}",
            color=color,
        )
        for idx, item in enumerate(summary.top_listings, start=1):
            badge = " 🔥 **BELOW TARGET!**" if (alert_price and item.price_inr <= alert_price) else ""
            embed.add_field(
                name=f"#{idx} — {format_inr(item.price_inr)} • {item.store}{badge}",
                value=f"[{item.title[:100]}]({item.url})",
                inline=False,
            )
    else:
        embed = discord.Embed(
            title=title,
            description=(
                f"No in-stock RTX 5070 desktop GPU listings found across "
                f"{len(summary.store_results)} stores at {now_ist}."
            ),
            color=discord.Color.orange(),
        )

    ok_count = sum(1 for r in summary.store_results if r.status == "ok")
    empty_count = sum(1 for r in summary.store_results if r.status == "empty")
    blocked_count = sum(1 for r in summary.store_results if r.status == "blocked")
    err_count = sum(1 for r in summary.store_results if r.status == "error")

    embed.set_footer(
        text=(
            f"Stores: {ok_count} with stock | {empty_count} no match | "
            f"{blocked_count} blocked | {err_count} error"
        )
    )
    return embed


def build_jobs_embed(
    jobs_list: list[JobListing],
    summary: JobScrapeSummary,
    title: str = "AI/ML & SWE Jobs (2027 Batch • Intern-to-FTE & Full-Time)",
) -> discord.Embed:
    """Create a rich Discord embed for matching AI/ML & SWE job alerts."""
    now_ist = datetime.now(BOT_TZ).strftime("%d %b %Y, %I:%M %p IST")
    if jobs_list:
        embed = discord.Embed(
            title=title,
            description=f"Showing {len(jobs_list)} matching role(s) • {now_ist}",
            color=discord.Color.purple(),
        )
        for idx, job in enumerate(jobs_list[:10], start=1):
            pay = f" • {job.stipend_or_ctc}" if job.stipend_or_ctc else ""
            embed.add_field(
                name=f"{idx}. {job.title[:85]} — {job.company[:35]}",
                value=f"**{job.job_type}** • {job.location}{pay} • [{job.source}]({job.url})",
                inline=False,
            )
    else:
        embed = discord.Embed(
            title=title,
            description=f"No matching new roles found right now ({now_ist}).",
            color=discord.Color.orange(),
        )

    ok_count = sum(1 for r in summary.source_results if r.status == "ok")
    empty_count = sum(1 for r in summary.source_results if r.status == "empty")
    blocked_count = sum(1 for r in summary.source_results if r.status == "blocked")
    err_count = sum(1 for r in summary.source_results if r.status == "error")
    embed.set_footer(
        text=(
            f"Sources: {ok_count} with matches | {empty_count} no match | "
            f"{blocked_count} blocked | {err_count} error"
        )
    )
    return embed


def next_scheduled_run(cfg: GuildConfig, now: Optional[datetime] = None) -> datetime:
    """Compute the next scheduled datetime in BOT_TZ for a guild config."""
    current = now or datetime.now(BOT_TZ)
    candidates: list[datetime] = []
    for t_str in (cfg.time_1, cfg.time_2):
        hour, minute = map(int, t_str.split(":"))
        dt = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if dt <= current:
            dt += timedelta(days=1)
        candidates.append(dt)
    return min(candidates)


class PriceTrackerBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.storage = Storage(os.getenv("DB_PATH", "data/bot.db"))
        self.started_at = time.monotonic()
        self.last_summary: Optional[ScrapeSummary] = None
        self.last_job_summary: Optional[JobScrapeSummary] = None

    async def setup_hook(self) -> None:
        await self.tree.sync()
        if not self.scheduled_price_check.is_running():
            self.scheduled_price_check.start()
        if not self.scheduled_job_check.is_running():
            self.scheduled_job_check.start()
        logger.info("Slash commands synced and schedulers started.")

    async def on_ready(self) -> None:
        logger.info("Logged in as %s (ID: %s)", self.user, self.user.id if self.user else "?")

    async def run_and_record_scrape(self) -> ScrapeSummary:
        summary = await fetch_all_stores(top_n=5)
        self.last_summary = summary
        if summary.top_listings:
            self.storage.record_prices(
                [(i.store, i.title, i.price_inr, i.url) for i in summary.top_listings]
            )
        return summary

    @tasks.loop(minutes=1)
    async def scheduled_price_check(self) -> None:
        now = datetime.now(BOT_TZ)
        hhmm = now.strftime("%H:%M")
        today_key = now.strftime("%Y-%m-%d")

        active_configs = self.storage.list_active_configs()
        due_guilds: list[tuple[GuildConfig, int]] = []
        for cfg in active_configs:
            if cfg.time_1 == hhmm and cfg.last_posted_slot_1 != today_key:
                due_guilds.append((cfg, 1))
            elif cfg.time_2 == hhmm and cfg.last_posted_slot_2 != today_key:
                due_guilds.append((cfg, 2))

        if not due_guilds:
            return

        logger.info("Running scheduled RTX 5070 scrape for %d guild(s) at %s", len(due_guilds), hhmm)
        summary = await self.run_and_record_scrape()

        for cfg, slot in due_guilds:
            if cfg.channel_id is None:
                continue
            channel = self.get_channel(cfg.channel_id)
            if channel is None:
                try:
                    channel = await self.fetch_channel(cfg.channel_id)
                except Exception as exc:
                    logger.warning("Could not fetch channel %s: %s", cfg.channel_id, exc)
                    continue

            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                continue

            embed = build_prices_embed(summary, alert_price=cfg.alert_price)
            content = None
            if (
                cfg.alert_price
                and summary.top_listings
                and summary.top_listings[0].price_inr <= cfg.alert_price
            ):
                role_ping = f"<@&{cfg.alert_role_id}> " if cfg.alert_role_id else ""
                content = (
                    f"{role_ping}🚨 **RTX 5070 Price Alert!** "
                    f"Found at **{format_inr(summary.top_listings[0].price_inr)}** "
                    f"(target: {format_inr(cfg.alert_price)})!"
                )

            try:
                await channel.send(content=content, embed=embed)
                self.storage.mark_slot_posted(cfg.guild_id, slot, today_key)
            except Exception as exc:
                logger.warning("Failed to post to channel %s: %s", cfg.channel_id, exc)

    @scheduled_price_check.before_loop
    async def before_scheduled_check(self) -> None:
        await self.wait_until_ready()

    @tasks.loop(minutes=15)
    async def scheduled_job_check(self) -> None:
        now_utc = datetime.now(timezone.utc)
        active_configs = self.storage.list_active_job_configs()
        due_configs: list[JobConfig] = []
        for cfg in active_configs:
            if not cfg.last_checked_at:
                due_configs.append(cfg)
                continue
            try:
                last_dt = datetime.fromisoformat(cfg.last_checked_at)
                if now_utc - last_dt >= timedelta(hours=cfg.interval_hours):
                    due_configs.append(cfg)
            except ValueError:
                due_configs.append(cfg)

        if not due_configs:
            return

        logger.info("Running scheduled AI/ML job check for %d guild(s)", len(due_configs))
        summary = await fetch_all_jobs(limit=25)
        self.last_job_summary = summary

        unseen_keys = self.storage.filter_unseen_job_keys([j.job_key for j in summary.jobs])
        new_jobs = [j for j in summary.jobs if j.job_key in unseen_keys]

        if new_jobs:
            self.storage.mark_jobs_seen(
                [(j.job_key, j.title, j.company, j.source, j.url) for j in new_jobs]
            )

        now_iso = now_utc.isoformat()
        for cfg in due_configs:
            self.storage.update_job_last_checked(cfg.guild_id, now_iso)
            if not new_jobs or cfg.channel_id is None:
                continue

            channel = self.get_channel(cfg.channel_id)
            if channel is None:
                try:
                    channel = await self.fetch_channel(cfg.channel_id)
                except Exception as exc:
                    logger.warning("Could not fetch job channel %s: %s", cfg.channel_id, exc)
                    continue

            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                continue

            embed = build_jobs_embed(new_jobs[:10], summary, title="New AI/ML & SWE Job Alerts")
            role_ping = f"<@&{cfg.ping_role_id}> " if cfg.ping_role_id else ""
            content = f"{role_ping}💼 **{len(new_jobs)} new matching job(s) found!**" if role_ping else None
            try:
                await channel.send(content=content, embed=embed)
            except Exception as exc:
                logger.warning("Failed to post job alerts to %s: %s", cfg.channel_id, exc)

    @scheduled_job_check.before_loop
    async def before_scheduled_job_check(self) -> None:
        await self.wait_until_ready()


bot = PriceTrackerBot()


@bot.tree.command(name="ping", description="Check bot latency, uptime, and scheduler status.")
async def cmd_ping(interaction: discord.Interaction) -> None:
    latency_ms = round(bot.latency * 1000)
    uptime_sec = int(time.monotonic() - bot.started_at)
    hours, rem = divmod(uptime_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    scheduler_state = "Running" if bot.scheduled_price_check.is_running() else "Stopped"

    embed = discord.Embed(title="Pong! 🏓", color=discord.Color.blurple())
    embed.add_field(name="Latency", value=f"{latency_ms} ms", inline=True)
    embed.add_field(name="Uptime", value=f"{hours}h {minutes}m {seconds}s", inline=True)
    embed.add_field(name="Scheduler", value=scheduler_state, inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="prices",
    description="Scrape Indian hardware stores right now and show the 5 lowest RTX 5070 prices.",
)
async def cmd_prices(interaction: discord.Interaction) -> None:
    await interaction.response.defer(thinking=True)
    cfg = bot.storage.get_guild_config(interaction.guild_id) if interaction.guild_id else None
    summary = await bot.run_and_record_scrape()
    embed = build_prices_embed(
        summary,
        alert_price=cfg.alert_price if cfg else None,
    )
    await interaction.followup.send(embed=embed)


@bot.tree.command(
    name="set-times",
    description="Set the 2 daily check times (24-hour HH:MM in IST, e.g. 09:00 and 21:00).",
)
@app_commands.describe(
    time1="First daily check time in 24h HH:MM IST (e.g. 09:00)",
    time2="Second daily check time in 24h HH:MM IST (e.g. 21:00)",
)
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_set_times(
    interaction: discord.Interaction, time1: str, time2: str
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    try:
        t1 = validate_time_str(time1)
        t2 = validate_time_str(time2)
    except ValueError as exc:
        await interaction.response.send_message(str(exc), ephemeral=True)
        return

    if t1 == t2:
        await interaction.response.send_message(
            "Please provide two different times for the twice-daily checks.",
            ephemeral=True,
        )
        return

    cfg = bot.storage.get_guild_config(interaction.guild_id)
    cfg.time_1 = t1
    cfg.time_2 = t2
    cfg.last_posted_slot_1 = None
    cfg.last_posted_slot_2 = None
    bot.storage.upsert_guild_config(cfg)

    channel_note = (
        f"Updates will post in <#{cfg.channel_id}>."
        if cfg.channel_id
        else "Now run `/set-channel` to choose where daily updates should be posted."
    )
    await interaction.response.send_message(
        f"Daily check times updated to **{t1}** and **{t2}** ({BOT_TZ_NAME}). {channel_note}"
    )


@bot.tree.command(
    name="set-channel",
    description="Set the channel where daily RTX 5070 price updates are posted.",
)
@app_commands.describe(channel="Target text channel for daily price posts")
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_set_channel(
    interaction: discord.Interaction, channel: discord.TextChannel
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_guild_config(interaction.guild_id)
    cfg.channel_id = channel.id
    cfg.enabled = True
    bot.storage.upsert_guild_config(cfg)

    await interaction.response.send_message(
        f"Daily RTX 5070 price updates will be posted in {channel.mention} "
        f"at **{cfg.time_1}** and **{cfg.time_2}** ({BOT_TZ_NAME})."
    )


@bot.tree.command(
    name="toggle-auto",
    description="Enable or pause automatic twice-daily price posts in this server.",
)
@app_commands.describe(enabled="True to enable automatic posts, False to pause them")
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_toggle_auto(interaction: discord.Interaction, enabled: bool) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_guild_config(interaction.guild_id)
    cfg.enabled = enabled
    bot.storage.upsert_guild_config(cfg)
    state = "enabled ✅" if enabled else "paused ⏸️"
    await interaction.response.send_message(f"Automatic twice-daily price posts are now **{state}**.")


@bot.tree.command(
    name="set-alert",
    description="Set a target INR price alert (enter 0 to disable).",
)
@app_commands.describe(
    max_price_inr="Alert when RTX 5070 is at or below this INR price (0 to clear)",
    role="Optional role to ping when the target price is reached",
)
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_set_alert(
    interaction: discord.Interaction,
    max_price_inr: app_commands.Range[int, 0, 200000],
    role: Optional[discord.Role] = None,
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_guild_config(interaction.guild_id)
    if max_price_inr == 0:
        cfg.alert_price = None
        cfg.alert_role_id = None
        bot.storage.upsert_guild_config(cfg)
        await interaction.response.send_message("Price alert cleared.")
        return

    cfg.alert_price = max_price_inr
    cfg.alert_role_id = role.id if role else None
    bot.storage.upsert_guild_config(cfg)
    role_msg = f" and will ping {role.mention}" if role else ""
    await interaction.response.send_message(
        f"Price alert set to **{format_inr(max_price_inr)}**{role_msg}."
    )


@bot.tree.command(
    name="status",
    description="Show current schedule, target channel, and alert settings for this server.",
)
async def cmd_status(interaction: discord.Interaction) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_guild_config(interaction.guild_id)
    next_dt = next_scheduled_run(cfg)

    embed = discord.Embed(title="RTX 5070 Tracker Settings", color=discord.Color.blue())
    embed.add_field(
        name="Target Channel",
        value=f"<#{cfg.channel_id}>" if cfg.channel_id else "Not set (use `/set-channel`)",
        inline=True,
    )
    embed.add_field(
        name="Auto-Posting",
        value="Enabled ✅" if cfg.enabled else "Paused ⏸️",
        inline=True,
    )
    embed.add_field(
        name=f"Check Times ({BOT_TZ_NAME})",
        value=f"`{cfg.time_1}` and `{cfg.time_2}`",
        inline=True,
    )
    embed.add_field(
        name="Next Scheduled Check",
        value=next_dt.strftime("%d %b %Y, %I:%M %p IST"),
        inline=True,
    )
    embed.add_field(
        name="Price Alert",
        value=format_inr(cfg.alert_price) if cfg.alert_price else "None",
        inline=True,
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="stores",
    description="Show all monitored Indian hardware stores and their latest scrape status.",
)
async def cmd_stores(interaction: discord.Interaction) -> None:
    if bot.last_summary is None:
        names = "\n".join(f"• {name}" for name in get_store_names())
        embed = discord.Embed(
            title="Monitored Indian Hardware Stores",
            description=f"{names}\n\nRun `/prices` to check live status for each store.",
            color=discord.Color.blurple(),
        )
        await interaction.response.send_message(embed=embed)
        return

    lines = []
    icons = {"ok": "✅", "empty": "⚪", "blocked": "🛡️", "error": "❌"}
    for res in bot.last_summary.store_results:
        icon = icons.get(res.status, "❓")
        detail = f"{len(res.listings)} found" if res.status == "ok" else (res.error or res.status)
        lines.append(f"{icon} **{res.store}** — {detail}")

    embed = discord.Embed(
        title="Monitored Indian Hardware Stores (Last Run)",
        description="\n".join(lines),
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="history",
    description="Show the lowest recorded RTX 5070 price seen by the bot so far.",
)
async def cmd_history(interaction: discord.Interaction) -> None:
    lowest = bot.storage.get_lowest_ever()
    if lowest is None:
        await interaction.response.send_message(
            "No price history recorded yet. Run `/prices` first!"
        )
        return

    recent = bot.storage.get_recent_lowest(limit=5)
    embed = discord.Embed(
        title="RTX 5070 Price History",
        color=discord.Color.teal(),
    )
    embed.add_field(
        name=f"🏆 All-Time Lowest Recorded: {format_inr(lowest.price_inr)} ({lowest.store})",
        value=f"[{lowest.title[:100]}]({lowest.url})",
        inline=False,
    )
    recent_lines = [
        f"• **{format_inr(r.price_inr)}** — {r.store} ([link]({r.url}))"
        for r in recent
    ]
    embed.add_field(name="Recent Recorded Lows", value="\n".join(recent_lines), inline=False)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="job-setup",
    description="Configure the channel & interval for AI/ML 2027 job alerts (Intern-to-FTE & Full-Time).",
)
@app_commands.describe(
    channel="Channel where new job alerts will be posted",
    interval_hours="How often to check for new jobs in hours (1 to 24, default 6)",
    ping_role="Optional role to ping when new matching jobs are found",
)
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_job_setup(
    interaction: discord.Interaction,
    channel: discord.TextChannel,
    interval_hours: app_commands.Range[int, 1, 24] = 6,
    ping_role: Optional[discord.Role] = None,
) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_job_config(interaction.guild_id)
    cfg.channel_id = channel.id
    cfg.interval_hours = interval_hours
    cfg.ping_role_id = ping_role.id if ping_role else None
    cfg.enabled = True
    bot.storage.upsert_job_config(cfg)

    role_note = f" and ping {ping_role.mention}" if ping_role else ""
    await interaction.response.send_message(
        f"Job alerts configured! New **AI/ML & SWE (Intern-to-FTE & Full-Time)** roles "
        f"will be posted in {channel.mention} every **{interval_hours}h**{role_note}."
    )


@bot.tree.command(
    name="jobs-now",
    description="Fetch matching AI/ML & SWE jobs right now (Intern-to-FTE & Full-Time).",
)
@app_commands.describe(query="Optional keyword filter (e.g. genai, llm, python, backend)")
async def cmd_jobs_now(
    interaction: discord.Interaction, query: Optional[str] = None
) -> None:
    await interaction.response.defer(thinking=True)
    summary = await fetch_all_jobs(query=query, limit=10)
    bot.last_job_summary = summary
    title = (
        f"AI/ML & SWE Jobs matching '{query}'"
        if query
        else "AI/ML & SWE Jobs (2027 Batch • Intern-to-FTE & Full-Time)"
    )
    embed = build_jobs_embed(summary.jobs, summary, title=title)
    await interaction.followup.send(embed=embed)


@bot.tree.command(
    name="job-toggle",
    description="Enable or pause automatic job alerts in this server.",
)
@app_commands.describe(enabled="True to enable job alerts, False to pause them")
@app_commands.checks.has_permissions(manage_guild=True)
async def cmd_job_toggle(interaction: discord.Interaction, enabled: bool) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_job_config(interaction.guild_id)
    cfg.enabled = enabled
    bot.storage.upsert_job_config(cfg)
    state = "enabled ✅" if enabled else "paused ⏸️"
    await interaction.response.send_message(f"Automatic job alerts are now **{state}**.")


@bot.tree.command(
    name="job-status",
    description="View current job alert settings and tracked job count.",
)
async def cmd_job_status(interaction: discord.Interaction) -> None:
    if interaction.guild_id is None:
        await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
        return

    cfg = bot.storage.get_job_config(interaction.guild_id)
    embed = discord.Embed(title="Job Alerts Settings (2027 AI/ML)", color=discord.Color.purple())
    embed.add_field(
        name="Target Channel",
        value=f"<#{cfg.channel_id}>" if cfg.channel_id else "Not set (use `/job-setup`)",
        inline=True,
    )
    embed.add_field(
        name="Auto-Alerts",
        value="Enabled ✅" if cfg.enabled else "Paused ⏸️",
        inline=True,
    )
    embed.add_field(name="Check Interval", value=f"Every {cfg.interval_hours}h", inline=True)
    embed.add_field(
        name="Role Filter",
        value="AI/ML & SWE (Intern-to-FTE + Full-Time, 2027/Fresher)",
        inline=False,
    )
    embed.add_field(
        name="Seen Jobs Tracked",
        value=str(bot.storage.count_seen_jobs()),
        inline=True,
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="job-sources",
    description="Show all monitored job sources and their latest fetch status.",
)
async def cmd_job_sources(interaction: discord.Interaction) -> None:
    if bot.last_job_summary is None:
        names = "\n".join(f"• {name}" for name in get_job_source_names())
        embed = discord.Embed(
            title="Monitored Job Sources",
            description=f"{names}\n\nRun `/jobs-now` to check live status for each source.",
            color=discord.Color.purple(),
        )
        await interaction.response.send_message(embed=embed)
        return

    icons = {"ok": "✅", "empty": "⚪", "blocked": "🛡️", "error": "❌"}
    lines = []
    for res in bot.last_job_summary.source_results:
        icon = icons.get(res.status, "❓")
        detail = f"{len(res.jobs)} matched" if res.status == "ok" else (res.error or res.status)
        lines.append(f"{icon} **{res.source}** — {detail}")

    embed = discord.Embed(
        title="Monitored Job Sources (Last Run)",
        description="\n".join(lines),
        color=discord.Color.purple(),
    )
    await interaction.response.send_message(embed=embed)


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    if isinstance(error, app_commands.MissingPermissions):
        msg = "You need the **Manage Server** permission to use this command."
    else:
        logger.exception("Slash command error: %s", error)
        msg = f"Command failed: {error}"

    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


def main() -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set. Add it to .env or environment variables.")
    bot.run(token)


if __name__ == "__main__":
    main()
