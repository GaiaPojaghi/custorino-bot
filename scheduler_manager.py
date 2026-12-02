import asyncio
import datetime
import json
import logging
from typing import Dict, Any, List, Callable, Optional
from zoneinfo import ZoneInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

import config

logger = logging.getLogger("SchedulerManager")

class BookingScheduler:
    def __init__(self, execute_callback: Callable):
        self.scheduler = AsyncIOScheduler(timezone="Europe/Rome")
        self.execute_callback = execute_callback
        self.jobs_data: List[Dict[str, Any]] = []

    def start(self):
        if not self.scheduler.running:
            try:
                self.scheduler.start()
                logger.info("APScheduler avviato.")
            except RuntimeError:
                # If called outside an active event loop, defer start until loop is available
                logger.info("APScheduler avvio differito al loop asyncio.")
            self.load_and_restore_jobs()

    def save_jobs(self):
        try:
            with open(config.JOBS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.jobs_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Errore salvataggio jobs.json: {e}")

    def load_and_restore_jobs(self):
        if not config.JOBS_FILE.exists():
            return
        try:
            with open(config.JOBS_FILE, "r", encoding="utf-8") as f:
                self.jobs_data = json.load(f)
            
            logger.info(f"Caricamento di {len(self.jobs_data)} job salvati...")
            for job_info in list(self.jobs_data):
                job_id = job_info.get("job_id")
                job_type = job_info.get("type", "weekly")
                target_day = job_info.get("target_day") # 0-6
                target_time = job_info.get("target_time") # "18:00"
                chat_id = job_info.get("chat_id")

                if job_type == "weekly":
                    self._schedule_weekly_internal(job_id, target_day, target_time, chat_id)
                elif job_type == "one_off":
                    target_date_str = job_info.get("target_date")
                    if target_date_str:
                        target_date = datetime.datetime.strptime(target_date_str, "%Y-%m-%d").date()
                        # Only restore if future
                        today_rome = datetime.datetime.now(ZoneInfo("Europe/Rome")).date()
                        if target_date >= today_rome:
                            self._schedule_one_off_internal(job_id, target_date, target_time, chat_id)
                        else:
                            self.jobs_data.remove(job_info)
            self.save_jobs()
        except Exception as e:
            logger.error(f"Errore ripristino jobs: {e}")

    def add_weekly_job(self, target_day: int, target_time: str, chat_id: int) -> Dict[str, Any]:
        """
        Schedules a recurring weekly booking.
        target_day: 0=Lunedì ... 6=Domenica.
        Booking opens 48h before at 00:00:00.
        Opening day = (target_day - 2) % 7
        Pre-warm starts at (opening_day - 1) % 7 at 23:59:45.
        """
        job_id = f"weekly_{target_day}_{target_time.replace(':', '')}"
        
        # Remove existing job with same ID if any
        self.remove_job(job_id)

        job_info = {
            "job_id": job_id,
            "type": "weekly",
            "target_day": target_day,
            "target_day_name": config.DAYS_IT.get(target_day, ""),
            "target_time": target_time,
            "chat_id": chat_id,
            "created_at": datetime.datetime.now().isoformat()
        }
        self.jobs_data.append(job_info)
        self.save_jobs()

        self._schedule_weekly_internal(job_id, target_day, target_time, chat_id)
        return job_info

    def _schedule_weekly_internal(self, job_id: str, target_day: int, target_time: str, chat_id: int):
        # Booking for target session happens in the night before at 00:00:00.
        # e.g. target_day = 2 (Mercoledì) -> prenotazione la notte tra Lunedì e Martedì alle 00:00:00!
        # Prewarm: Lunedì alle 23:58:30 -> login anticipato con largo margine, a mezzanotte (Martedì 00:00:00) prenota per Mercoledì.
        opening_day = (target_day - 1) % 7
        prewarm_day = (target_day - 2) % 7

        trigger = CronTrigger(
            day_of_week=prewarm_day,
            hour=23,
            minute=58,
            second=30,
            timezone="Europe/Rome"
        )

        async def job_coro():
            rome_tz = ZoneInfo("Europe/Rome")
            now = datetime.datetime.now(rome_tz)
            # In 2 days from prewarm evening (e.g. Lunedì sera 23:58:30 + 2 days = Mercoledì)
            session_date = (now + datetime.timedelta(days=2)).date()
            logger.info(f"Triggering pre-warmed weekly booking for session {session_date} {target_time}...")
            await self.execute_callback(
                target_date=session_date,
                target_time=target_time,
                chat_id=chat_id,
                wait_until_midnight=True
            )

        self.scheduler.add_job(
            job_coro,
            trigger=trigger,
            id=job_id,
            replace_existing=True
        )
        logger.info(f"Job ricorrente programmato: {job_id} (Prewarm notte {config.DAYS_IT[prewarm_day]} 23:58:30 -> Scatto notte {config.DAYS_IT[prewarm_day]}/{config.DAYS_IT[opening_day]} 00:00:00 per {config.DAYS_IT[target_day]})")

    def add_one_off_job(self, target_date: datetime.date, target_time: str, chat_id: int) -> Dict[str, Any]:
        """
        Schedules a one-off booking in the night before at midnight.
        """
        job_id = f"oneoff_{target_date.strftime('%Y%m%d')}_{target_time.replace(':', '')}"
        self.remove_job(job_id)

        job_info = {
            "job_id": job_id,
            "type": "one_off",
            "target_date": target_date.strftime("%Y-%m-%d"),
            "target_day_name": config.DAYS_IT.get(target_date.weekday(), ""),
            "target_time": target_time,
            "chat_id": chat_id,
            "created_at": datetime.datetime.now().isoformat()
        }
        self.jobs_data.append(job_info)
        self.save_jobs()

        self._schedule_one_off_internal(job_id, target_date, target_time, chat_id)
        return job_info

    def _schedule_one_off_internal(self, job_id: str, target_date: datetime.date, target_time: str, chat_id: int):
        # e.g. target_date = Mercoledì -> prenotazione la notte tra Lunedì e Martedì alle 00:00:00
        # prewarm_datetime = Lunedì alle 23:58:30 (Europe/Rome)
        rome_tz = ZoneInfo("Europe/Rome")
        prewarm_date = target_date - datetime.timedelta(days=2)
        prewarm_datetime = datetime.datetime.combine(
            prewarm_date,
            datetime.time(23, 58, 30)
        ).replace(tzinfo=rome_tz)
        now = datetime.datetime.now(rome_tz)
        
        # If prewarm already passed (for example, target_date is today or tomorrow, which are ALREADY open):
        if prewarm_datetime <= now:
            run_date = now + datetime.timedelta(seconds=2)
            wait_midnight = False
        else:
            run_date = prewarm_datetime
            wait_midnight = True

        trigger = DateTrigger(run_date=run_date, timezone="Europe/Rome")

        async def job_coro():
            logger.info(f"Triggering one-off booking for {target_date} {target_time} (wait_midnight={wait_midnight})...")
            await self.execute_callback(
                target_date=target_date,
                target_time=target_time,
                chat_id=chat_id,
                wait_until_midnight=wait_midnight
            )
            # Remove from active jobs after execution
            self.remove_job(job_id)

        self.scheduler.add_job(
            job_coro,
            trigger=trigger,
            id=job_id,
            replace_existing=True
        )
        logger.info(f"Job una-tantum programmato: {job_id} alle {run_date} (wait_midnight={wait_midnight})")

    def remove_job(self, job_id: str) -> bool:
        if self.scheduler.get_job(job_id):
            self.scheduler.remove_job(job_id)
        prev_len = len(self.jobs_data)
        self.jobs_data = [j for j in self.jobs_data if j.get("job_id") != job_id]
        if len(self.jobs_data) != prev_len:
            self.save_jobs()
            return True
        return False

    def list_jobs(self) -> List[Dict[str, Any]]:
        return self.jobs_data
