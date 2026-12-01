
import json
import math
from datetime import datetime, timedelta, timezone

from workers import (
    WorkerEntrypoint,
    DurableObject,
    Response,
    fetch,
)

TELEGRAM_API = "https://api.telegram.org"

TEHRAN_OFFSET = timedelta(hours=3, minutes=30)


async def send_message(token, chat_id, text):
    url = f"{TELEGRAM_API}/bot{token}/sendMessage"

    response = await fetch(
        url,
        method="POST",
        headers={
            "Content-Type": "application/json"
        },
        body=json.dumps({
            "chat_id": chat_id,
            "text": text
        }, ensure_ascii=False)
    )

    if response.status != 200:
        raise RuntimeError(
            f"Telegram error: {response.status}"
        )


class Countdown(DurableObject):

    async def handle_update(self, update):

        message = update.get("message")

        if not message:
            return

        chat_id = message.get("chat", {}).get("id")
        text = message.get("text") or ""

        if not chat_id:
            return

        update_id = update.get("update_id")

        last_id = await self.ctx.storage.get(
            "last_update_id"
        )

        if (
            update_id is not None
            and last_id is not None
            and update_id <= last_id
        ):
            return

        command = ""
        if text.strip():
            command = text.strip().split()[0].split("@")[0]

        if command == "/start":

            active = await self.ctx.storage.get("active")

            if active:
                await send_message(
                    self.env.BOT_TOKEN,
                    chat_id,
                    "⏳ شمارش معکوس از قبل فعاله!"
                )
            else:
                await self.start_countdown(chat_id)

        if update_id is not None:
            await self.ctx.storage.put(
                "last_update_id",
                update_id
            )

    async def start_countdown(self, chat_id):

        now = datetime.now(timezone.utc)

        tehran_now = now + TEHRAN_OFFSET

        target_tehran = (
            tehran_now.replace(
                hour=0,
                minute=0,
                second=0,
                microsecond=0
            )
            + timedelta(days=1)
        )

        target_utc = target_tehran - TEHRAN_OFFSET

        target_ms = int(target_utc.timestamp() * 1000)

        await self.ctx.storage.put("active", True)
        await self.ctx.storage.put("chat_id", chat_id)
        await self.ctx.storage.put("target_ms", target_ms)

        # Schedule the first alarm before sending messages
        self.schedule_next_minute()

        await send_message(
            self.env.BOT_TOKEN,
            chat_id,
            "🚀 شمارش معکوس تا ساعت ۱۲ شروع شد!"
        )

        remaining = (
            target_utc - datetime.now(timezone.utc)
        ).total_seconds()

        minutes = math.ceil(remaining / 60)

        await send_message(
            self.env.BOT_TOKEN,
            chat_id,
            f"⏳ {minutes} دقیقه مونده!"
        )

        await self.ctx.storage.put(
            "last_minutes",
            minutes
        )

    def schedule_next_minute(self):

        now = datetime.now(timezone.utc)

        next_minute = (
            now.replace(second=0, microsecond=0)
            + timedelta(minutes=1)
        )

        alarm_ms = int(next_minute.timestamp() * 1000)

        self.ctx.storage.setAlarm(alarm_ms)

    async def alarm(self):

        active = await self.ctx.storage.get("active")

        if not active:
            return

        chat_id = await self.ctx.storage.get("chat_id")
        target_ms = await self.ctx.storage.get("target_ms")

        now_ms = int(
            datetime.now(timezone.utc).timestamp() * 1000
        )

        remaining = (target_ms - now_ms) / 1000

        if remaining <= 0:

            await send_message(
                self.env.BOT_TOKEN,
                chat_id,
                "🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉🎉 !تولدتتتتتت مبارکککککککککککک جوجهههه"
            )

            await self.ctx.storage.deleteAll()
            return

        minutes = math.ceil(remaining / 60)

        last_minutes = await self.ctx.storage.get(
            "last_minutes"
        )

        if minutes != last_minutes:

            await send_message(
                self.env.BOT_TOKEN,
                chat_id,
                f"⏳ {minutes} دقیقه مونده!"
            )

            await self.ctx.storage.put(
                "last_minutes",
                minutes
            )

        self.schedule_next_minute()


class Default(WorkerEntrypoint):

    async def fetch(self, request):

        if request.method == "GET":
            return Response("Telegram bot is running!")

        if request.method != "POST":
            return Response(
                "Method not allowed",
                status=405
            )

        received_secret = request.headers.get(
            "X-Telegram-Bot-Api-Secret-Token"
        )

        if received_secret != self.env.WEBHOOK_SECRET:
            return Response("Forbidden", status=403)

        update = await request.json()

        message = update.get("message") or {}
        chat_id = message.get("chat", {}).get("id")

        if not chat_id:
            return Response("OK")

        stub = self.env.COUNTDOWNS.getByName(
            str(chat_id)
        )

        await stub.handle_update(update)

        return Response("OK")
