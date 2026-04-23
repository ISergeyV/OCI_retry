#!/usr/bin/env python3
"""
OCI Resource Manager — автоматический retry Apply до появления ресурсов.
Отправляет email при успехе или критической ошибке.
"""

import os
import subprocess
import json
import time
import smtplib
import sys
from email.mime.text import MIMEText
from datetime import datetime
from dotenv import load_dotenv

# Загружаем переменные из .env файла
load_dotenv()

# ─── НАСТРОЙКИ — измените под себя ───────────────────────────────────────────

STACK_ID      = os.getenv("STACK_ID")
EMAIL_FROM    = os.getenv("EMAIL_FROM")
EMAIL_TO      = os.getenv("EMAIL_TO")
EMAIL_APP_PWD = os.getenv("EMAIL_APP_PWD")

RETRY_INTERVAL_SEC = 300   # пауза между попытками (5 минут)
MAX_RETRIES        = 288   # максимум попыток (288 × 5 мин = 24 часа)
JOB_POLL_SEC       = 15    # как часто проверять статус текущего job

# ─────────────────────────────────────────────────────────────────────────────


def log(msg: str):
    """Печатает сообщение с временной меткой."""
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def send_email(subject: str, body: str):
    """
    Отправляет email через Gmail SMTP.
    Используем порт 587 + STARTTLS — это стандартный защищённый способ.
    App Password нужен потому что Google не разрешает обычный пароль
    для входа из скриптов (двухфакторная аутентификация).
    """
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"]    = EMAIL_FROM
        msg["To"]      = EMAIL_TO

        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()                          # шифруем соединение
            server.login(EMAIL_FROM, EMAIL_APP_PWD)    # входим с App Password
            server.sendmail(EMAIL_FROM, EMAIL_TO, msg.as_string())

        log(f"📧 Email отправлен: {subject}")
    except Exception as e:
        log(f"⚠️  Не удалось отправить email: {e}")


def oci(args: list) -> dict | None:
    """
    Запускает OCI CLI команду и возвращает JSON-ответ.
    OCI CLI уже настроен на вашем компьютере (файл ~/.oci/config),
    поэтому авторизация происходит автоматически.
    """
    cmd = ["oci"] + args + ["--output", "json"]
    try:
        # Увеличили таймаут до 180 сек, так как API OCI иногда сильно тормозит
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if result.returncode != 0:
            log(f"OCI CLI ошибка: {result.stderr.strip()}")
            return None
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        log("⏳ Таймаут соединения с OCI, ждём 10 минут...")
        return None
    except Exception as e:
        log(f"Ошибка запуска OCI CLI: {e}")
        return None


def create_apply_job() -> str | None:
    """
    Создаёт новый Apply job на стеке.
    AUTO_APPROVED означает — не ждать ручного подтверждения плана,
    сразу применять. Это эквивалент нажатия Apply в интерфейсе.
    """
    log("🚀 Создаём Apply job...")
    resp = oci([
        "resource-manager", "job", "create-apply-job",
        "--stack-id", STACK_ID,
        "--execution-plan-strategy", "AUTO_APPROVED"
    ])
    if resp and "data" in resp:
        job_id = resp["data"]["id"]
        log(f"   Job создан: {job_id}")
        return job_id
    return None


def wait_for_job(job_id: str) -> str:
    """
    Опрашивает статус job каждые JOB_POLL_SEC секунд.
    Возможные финальные статусы:
      SUCCEEDED  — всё хорошо, инстанс создан
      FAILED     — ошибка (нет ресурсов или другая)
      CANCELED   — отменён вручную
    """
    log(f"⏳ Ожидаем завершения job {job_id}...")
    while True:
        resp = oci([
            "resource-manager", "job", "get",
            "--job-id", job_id
        ])
        if resp and "data" in resp:
            status = resp["data"]["lifecycle-state"]
            log(f"   Статус: {status}")
            if status in ("SUCCEEDED", "FAILED", "CANCELED"):
                return status
        time.sleep(JOB_POLL_SEC)


def get_job_error(job_id: str) -> str:
    """Получает короткое сообщение об ошибке из статуса job."""
    resp = oci([
        "resource-manager", "job", "get",
        "--job-id", job_id
    ])
    if resp and "data" in resp:
        failure = resp["data"].get("failure-details", {})
        return failure.get("code", "") + " " + failure.get("message", "")
    return "неизвестная ошибка"

def get_job_logs(job_id: str) -> str:
    """Получает полные логи job для поиска скрытых ошибок."""
    resp = oci([
        "resource-manager", "job", "get-job-logs",
        "--job-id", job_id,
        "--all"  # Важно: без --all отдаст только первую страницу логов!
    ])
    if resp and "data" in resp:
        return "\n".join([e.get("message", "") for e in resp["data"]])
    return ""


def is_capacity_error(error_msg: str) -> bool:
    """Проверяет — это ошибка нехватки ресурсов или что-то другое."""
    capacity_keywords = [
        "out of host capacity",
        "insufficientservicecapacity",
        "no available capacity",
    ]
    error_lower = error_msg.lower()
    return any(kw in error_lower for kw in capacity_keywords)

def main():
    log("=" * 60)
    log("OCI Retry Script запущен")
    log(f"Stack: {STACK_ID}")
    log(f"Интервал между попытками: {RETRY_INTERVAL_SEC} сек")
    log(f"Максимум попыток: {MAX_RETRIES}")
    log("=" * 60)

    for attempt in range(1, MAX_RETRIES + 1):
        log(f"\n--- Попытка {attempt}/{MAX_RETRIES} ---")

        # 1. Создаём job
        job_id = create_apply_job()
        if not job_id:
            log("Не удалось создать job, ждём 10 минут...")
            time.sleep(600)
            continue

        # 2. Ждём результата
        status = wait_for_job(job_id)

        # 3. Анализируем результат
        if status == "SUCCEEDED":
            msg = f"✅ Инстанс успешно создан!\n\nStack: {STACK_ID}\nJob: {job_id}\nПопытка: {attempt}"
            log(msg)
            send_email("✅ OCI: инстанс создан!", msg)
            sys.exit(0)

        elif status == "FAILED":
            short_error = get_job_error(job_id)
            logs = get_job_logs(job_id)
            
            # Проверяем и короткую ошибку, и полные логи
            full_context = (short_error + "\n" + logs)
            
            log(f"❌ Job завершился с ошибкой: {short_error}")

            # Если это НЕ ошибка capacity — нет смысла повторять
            if not is_capacity_error(full_context):
                msg = f"Скрипт остановлен: неожиданная ошибка.\n\nJob: {job_id}\nОшибка: {short_error}"
                log("⛔ Это не ошибка capacity, останавливаемся.")
                send_email("⛔ OCI: неожиданная ошибка", msg)
                sys.exit(1)

            # Ошибка capacity — ждём и повторяем
            log(f"💤 Ресурсы недоступны. Следующая попытка через {RETRY_INTERVAL_SEC} сек...")

        elif status == "CANCELED":
            log("⛔ Job отменён вручную, останавливаемся.")
            sys.exit(1)

        # Ждём перед следующей попыткой
        if attempt < MAX_RETRIES:
            time.sleep(RETRY_INTERVAL_SEC)

    # Исчерпали все попытки
    msg = f"Скрипт завершил {MAX_RETRIES} попыток без успеха.\nStack: {STACK_ID}"
    log("⛔ Исчерпан лимит попыток.")
    send_email("⛔ OCI: лимит попыток исчерпан", msg)
    sys.exit(1)


if __name__ == "__main__":
    main()
