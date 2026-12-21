"""Percakapan agent penawaran: kirim pesan, konfirmasi usulan, riwayat, dan pencatatan pemakaian.

Tidak bergantung pada FastAPI. Klien model diberikan pemanggil, sehingga tes bisa memakai model palsu.
"""

import logging
import secrets
from datetime import date

import analytics
import quotes
from agent import FALLBACK, MODEL, reply, system_prompt, tenant_context
from agent_tools import QuoteTools
from auth import AppError, allowed
from db import as_tenant
from psycopg.types.json import Jsonb

MAX_MESSAGE = 1000
MAX_TURNS_KEPT = 8
MAX_THREADS_LISTED = 30
MAX_CALLS_PER_USER_HOUR = 150   # pelindung sederhana; kuota per paket menyusul di F6
MAX_CALLS_PER_TENANT_DAY = 1500
BUSY_SECONDS = 120
log = logging.getLogger("tom-niaga")


KINDS = {"quote": ("quote", "Tidak punya akses ke asisten penawaran"),
         "analytics": ("analytics", "Analitik hanya untuk manajer dan owner")}
FEATURE = {"quote": "quote_agent", "analytics": "analytics"}


def _require(user: dict, kind: str = "quote") -> None:
    permission, message = KINDS[kind]
    if not allowed(user, permission):
        raise AppError(403, message)


def _thread(conn, user: dict, thread_id, kind: str = "quote") -> dict:
    """Percakapan milik pengguna ini. Dipanggil di dalam as_tenant."""
    try:
        thread_id = int(thread_id)
    except (TypeError, ValueError) as e:
        raise AppError(404, "Percakapan tidak ditemukan") from e
    row = conn.execute(
        "SELECT id, title, messages, history, proposal, updated_at FROM chat_threads "
        "WHERE id = %s AND user_id = %s AND kind = %s",
        (thread_id, user["id"], kind),
    ).fetchone()
    if not row:
        raise AppError(404, "Percakapan tidak ditemukan")
    return dict(row)


def _public_proposal(proposal: dict | None) -> dict | None:
    if not proposal:
        return None
    return {"id": proposal["id"], "can_save": proposal["can_save"], **proposal["preview"]}


def _thread_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "messages": row["messages"],
        "proposal_id": row["proposal"]["id"] if row.get("proposal") else None,
        "updated_at": row["updated_at"].isoformat(),
    }


def list_threads(conn, user: dict, kind: str = "quote") -> list[dict]:
    _require(user, kind)
    with as_tenant(conn, user["tenant_id"]):
        rows = conn.execute(
            "SELECT id, title, updated_at FROM chat_threads WHERE user_id = %s AND kind = %s "
            "ORDER BY updated_at DESC LIMIT %s",
            (user["id"], kind, MAX_THREADS_LISTED),
        ).fetchall()
    return [{"id": r["id"], "title": r["title"], "updated_at": r["updated_at"].isoformat()} for r in rows]


def get_thread(conn, user: dict, thread_id, kind: str = "quote") -> dict:
    _require(user, kind)
    with as_tenant(conn, user["tenant_id"]):
        return _thread_json(_thread(conn, user, thread_id, kind))


def delete_thread(conn, user: dict, thread_id, kind: str = "quote") -> None:
    _require(user, kind)
    with as_tenant(conn, user["tenant_id"]):
        _thread(conn, user, thread_id, kind)
        conn.execute("DELETE FROM chat_threads WHERE id = %s AND user_id = %s", (int(thread_id), user["id"]))


def _check_limits(conn, user: dict) -> None:
    with as_tenant(conn, user["tenant_id"]):
        mine = conn.execute(
            "SELECT count(*) AS n FROM llm_calls WHERE user_id = %s AND created_at > now() - interval '1 hour'",
            (user["id"],),
        ).fetchone()["n"]
        tenant = conn.execute(
            "SELECT count(*) AS n FROM llm_calls WHERE created_at > now() - interval '1 day'"
        ).fetchone()["n"]
    if mine >= MAX_CALLS_PER_USER_HOUR:
        raise AppError(429, "Terlalu banyak permintaan ke asisten. Coba lagi sebentar lagi.")
    if tenant >= MAX_CALLS_PER_TENANT_DAY:
        raise AppError(429, "Kuota asisten perusahaan hari ini sudah habis. Coba lagi besok.")


def _claim(conn, user: dict, thread_id: int | None, message: str, kind: str = "quote") -> int:
    """Buat percakapan baru atau kunci yang lama supaya dua pesan tidak diproses bersamaan."""
    with as_tenant(conn, user["tenant_id"]):
        if thread_id is None:
            title = " ".join(message.split())[:60]
            return conn.execute(
                "INSERT INTO chat_threads (tenant_id, user_id, kind, title, busy_until) "
                "VALUES (%s, %s, %s, %s, now() + make_interval(secs => %s)) RETURNING id",
                (user["tenant_id"], user["id"], kind, title, BUSY_SECONDS),
            ).fetchone()["id"]
        _thread(conn, user, thread_id, kind)
        claimed = conn.execute(
            "UPDATE chat_threads SET busy_until = now() + make_interval(secs => %s) "
            "WHERE id = %s AND user_id = %s AND (busy_until IS NULL OR busy_until < now()) RETURNING id",
            (BUSY_SECONDS, int(thread_id), user["id"]),
        ).fetchone()
    if not claimed:
        raise AppError(409, "Pesan sebelumnya masih diproses. Tunggu sebentar.")
    return int(thread_id)


def _trim(history: list) -> list:
    """Simpan beberapa giliran terakhir, dipotong tepat di awal pesan pengguna."""
    starts = [i for i, step in enumerate(history) if step.get("type") == "user_input"]
    return history[starts[-MAX_TURNS_KEPT]:] if len(starts) > MAX_TURNS_KEPT else history


def _with_events(messages: list, message: str) -> str:
    """Kabarkan ke model kejadian dari tombol (misalnya draf tersimpan) sejak pesan terakhir."""
    events = []
    for m in reversed(messages):
        if m["role"] != "event":
            break
        events.insert(0, m["text"])
    if not events:
        return message
    return "[Catatan sistem, bukan dari pengguna: " + " ".join(events) + "]\n" + message


def _record_calls(conn, user: dict, calls: list, feature: str = "quote_agent") -> None:
    if not calls:
        return
    with as_tenant(conn, user["tenant_id"]):
        for c in calls:
            conn.execute(
                "INSERT INTO llm_calls (tenant_id, user_id, feature, model, input_tokens, output_tokens, "
                "thought_tokens, latency_ms, ok) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (user["tenant_id"], user["id"], feature, MODEL, c.get("input_tokens", 0), c.get("output_tokens", 0),
                 c.get("thought_tokens", 0), c["latency_ms"], c["ok"]),
            )


def send(conn, client, user: dict, thread_id, message: str, today: date | None = None) -> dict:
    """Proses satu pesan pengguna dan kembalikan percakapan terbaru."""
    _require(user)
    message = (message or "").strip()
    if not message or len(message) > MAX_MESSAGE:
        raise AppError(400, f"Pesan harus 1 sampai {MAX_MESSAGE} karakter")
    _check_limits(conn, user)
    thread_id = _claim(conn, user, None if thread_id is None else thread_id, message)

    with as_tenant(conn, user["tenant_id"]):
        thread = _thread(conn, user, thread_id)
    tools, trace, calls = QuoteTools(conn, user), [], []
    history = list(thread["history"])
    failed = False
    try:
        system = system_prompt(tenant_context(conn, user), user, today)
        text = reply(client, tools, system, history, _with_events(thread["messages"], message), trace, calls)
    except Exception as e:  # detail hanya di log
        log.exception("Agent penawaran gagal setelah %d tool: %s", len(trace), type(e).__name__)
        text, failed = FALLBACK, True
    _record_calls(conn, user, calls)

    messages = list(thread["messages"]) + [{"role": "user", "text": message}]
    answer: dict = {"role": "assistant", "text": text}
    proposal = thread["proposal"]
    if tools.proposal and not failed:
        proposal = {**tools.proposal, "id": secrets.token_hex(6)}
        answer["proposal"] = _public_proposal(proposal)
    messages.append(answer)

    with as_tenant(conn, user["tenant_id"]):
        conn.execute(
            "UPDATE chat_threads SET messages = %s, history = %s, proposal = %s, busy_until = NULL, "
            "updated_at = now() WHERE id = %s AND user_id = %s",
            (Jsonb(messages), Jsonb(_trim(history) if not failed else thread["history"]),
             Jsonb(proposal) if proposal else None, thread_id, user["id"]),
        )
        row = _thread(conn, user, thread_id)
    return {**_thread_json(row), "trace": [t["tool"] for t in trace]}


def confirm(conn, user: dict, thread_id, proposal_id: str, today: date | None = None) -> dict:
    """Simpan usulan terakhir sebagai draf. Hanya usulan yang sedang ditampilkan yang bisa disimpan."""
    _require(user)
    with as_tenant(conn, user["tenant_id"]):
        thread = _thread(conn, user, thread_id)
    proposal = thread["proposal"]
    if not proposal or proposal["id"] != proposal_id:
        raise AppError(409, "Usulan ini sudah tidak berlaku. Pakai usulan terbaru di percakapan.")
    quote = quotes.create(
        conn, user, proposal["customer"]["id"],
        [{"product_id": l["product_id"], "qty": l["qty"], "discount_pct": l["extra_discount_pct"]}
         for l in proposal["lines"]],
        proposal.get("note") or "", today=today,
    )
    messages = list(thread["messages"])
    for m in messages:
        if m.get("proposal") and m["proposal"]["id"] == proposal_id:
            m["proposal"]["saved_quote"] = {"id": quote["id"], "number": quote["number"]}
    messages.append({"role": "event", "text": f"Draf {quote['number']} tersimpan.",
                     "quote": {"id": quote["id"], "number": quote["number"]}})
    with as_tenant(conn, user["tenant_id"]):
        conn.execute(
            "UPDATE chat_threads SET messages = %s, proposal = NULL, updated_at = now() "
            "WHERE id = %s AND user_id = %s",
            (Jsonb(messages), int(thread_id), user["id"]),
        )
        row = _thread(conn, user, thread_id)
    return {**_thread_json(row), "quote": {"id": quote["id"], "number": quote["number"]}}


# ---------------------------------------------------------------- analitik

ANALYTICS_FALLBACK = "Maaf, saya belum bisa menjawab itu. Coba ulangi dengan pertanyaan yang lebih spesifik."


def ask(conn, client, user: dict, thread_id, message: str, today: date | None = None) -> dict:
    """Satu pertanyaan analitik: model menulis SQL lewat tool, hasilnya tampil sebagai tabel dan grafik."""
    _require(user, "analytics")
    message = (message or "").strip()
    if not message or len(message) > MAX_MESSAGE:
        raise AppError(400, f"Pesan harus 1 sampai {MAX_MESSAGE} karakter")
    _check_limits(conn, user)
    thread_id = _claim(conn, user, thread_id, message, "analytics")
    with as_tenant(conn, user["tenant_id"]):
        thread = _thread(conn, user, thread_id, "analytics")
        company = conn.execute("SELECT name FROM tenants").fetchone()["name"]
    tools, trace, calls = analytics.AnalyticsTools(conn, user), [], []
    history = list(thread["history"])
    failed = False
    try:
        text = reply(client, tools, analytics.system_prompt(company, user, today), history, message, trace, calls)
    except Exception as e:
        log.exception("Agent analitik gagal setelah %d tool: %s", len(trace), type(e).__name__)
        text, failed = ANALYTICS_FALLBACK, True
    _record_calls(conn, user, calls, "analytics")

    answer: dict = {"role": "assistant", "text": text}
    if tools.results and not failed:
        answer["results"] = tools.results[-3:]  # query terakhir biasanya yang dipakai untuk menjawab
    messages = list(thread["messages"]) + [{"role": "user", "text": message}, answer]
    with as_tenant(conn, user["tenant_id"]):
        conn.execute(
            "UPDATE chat_threads SET messages = %s, history = %s, busy_until = NULL, updated_at = now() "
            "WHERE id = %s AND user_id = %s",
            (Jsonb(messages), Jsonb(_trim(history) if not failed else thread["history"]), thread_id, user["id"]),
        )
        row = _thread(conn, user, thread_id, "analytics")
    return {**_thread_json(row), "trace": [t["tool"] for t in trace]}
