"""API Tom Niaga.

Jalankan: python -m uvicorn main:app --reload --env-file .env --port 8010
Semua endpoint di bawah /api; frontend meneruskan /api/* ke sini sehingga cookie satu origin.
"""

import logging
import os
from contextlib import asynccontextmanager
from urllib.parse import parse_qsl

from fastapi import Cookie, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, Response as RawResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

import agent
import analytics
import auth
import catalog
import chat
import oauth
import pdf
import quotes
import sales_data
import settings
import usage
import workflow
from db import as_tenant, connect, database_url

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("niaga")
SESSION_COOKIE = "niaga_session"
CLIENT_HEADER = ("x-niaga", "1")
# Dipanggil server klien MCP, bukan browser, dan tidak pernah membaca cookie.
COOKIELESS_PATHS = {"/api/mcp", "/api/oauth/register", "/api/oauth/token", "/api/oauth/revoke"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    database_url()  # gagal cepat jika DATABASE_URL kosong
    yield


app = FastAPI(title="Tom Niaga API", lifespan=lifespan)


@app.middleware("http")
async def require_client_header(request: Request, call_next):
    """Perlindungan CSRF: situs lain tidak bisa menambah header ini tanpa izin CORS."""
    name, value = CLIENT_HEADER
    # Permintaan dengan kunci API tidak memakai cookie, jadi tidak bisa dipalsukan situs lain.
    via_key = request.headers.get("authorization", "").startswith("Bearer ")
    exempt = via_key or request.url.path in COOKIELESS_PATHS
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(name) != value and not exempt:
        return JSONResponse({"detail": "Permintaan ditolak"}, status_code=403)
    return await call_next(request)


@app.exception_handler(auth.AppError)
async def app_error(request: Request, error: auth.AppError):
    body = {"detail": error.message}
    if getattr(error, "errors", None):
        body["errors"] = error.errors
    return JSONResponse(body, status_code=error.status)


def database():
    """Satu koneksi per permintaan."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def client_ip(request: Request) -> str:
    # Di Vercel alamat asli ada di x-forwarded-for (diisi proxy Vercel, bukan pengguna).
    forwarded = request.headers.get("x-forwarded-for", "") if os.getenv("VERCEL") else ""
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=auth.SESSION_DAYS * 86400,
        secure=bool(os.getenv("VERCEL")) or os.getenv("COOKIE_SECURE") == "1",
    )


# Rute yang boleh dipakai kunci API dan token OAuth (server MCP): baca data dan buat draf. Persetujuan, pengaturan,
# tim, import, dan kunci API sendiri hanya lewat aplikasi dengan cookie.
KEY_ROUTES = {
    ("GET", "/api/me"), ("GET", "/api/products"), ("GET", "/api/customers"),
    ("GET", "/api/quotes"), ("GET", "/api/quotes/{quote_id}"),
    ("POST", "/api/quotes/preview"), ("POST", "/api/quotes"),
    ("GET", "/api/analytics/dashboard"), ("GET", "/api/analytics/schema"), ("POST", "/api/analytics/sql"),
}


def bearer_user(conn, header: str, *, count: bool = True) -> dict | None:
    """Pemilik kunci API (tn_) atau access token OAuth (tna_) di header Authorization."""
    value = header.removeprefix("Bearer ").strip()
    find = oauth.user_for_token if value.startswith(oauth.ACCESS_PREFIX) else auth.user_for_key
    return run(find, conn, value, count=count)


def current_user(request: Request, conn=Depends(database), niaga_session: str | None = Cookie(None)) -> dict:
    header = request.headers.get("authorization", "")
    if header.startswith("Bearer "):
        route = request.scope.get("route")
        if (request.method, getattr(route, "path", "")) not in KEY_ROUTES:
            raise HTTPException(403, "Kunci API hanya untuk membaca data dan membuat draf penawaran")
        user = bearer_user(conn, header)
        if not user:
            raise HTTPException(401, "Kunci API atau token tidak berlaku atau sudah dicabut")
        return user
    user = auth.user_for(conn, niaga_session)
    if not user:
        raise HTTPException(401, "Silakan masuk dulu")
    return user


def run(fn, *args, **kwargs):
    """AuthError menjadi error HTTP dengan pesan yang aman untuk pengguna."""
    try:
        return fn(*args, **kwargs)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.message) from e


def public_user(user: dict) -> dict:
    return {
        "id": str(user["id"]),
        "name": user["name"],
        "email": user["email"],
        "role": user["role"],
        "tenant": {"id": str(user["tenant_id"]), "name": user["tenant_name"], "plan": user["plan"]},
        "permissions": sorted(auth.permissions(user)),
    }


class Signup(BaseModel):
    company: str
    name: str
    email: str
    password: str


class Login(BaseModel):
    email: str
    password: str


class InviteRequest(BaseModel):
    role: str


class AcceptInvite(BaseModel):
    name: str
    email: str
    password: str


class MemberUpdate(BaseModel):
    disabled: bool


class KeyRequest(BaseModel):
    name: str


class SqlRequest(BaseModel):
    sql: str


class CsvUpload(BaseModel):
    csv: str


class QuoteLine(BaseModel):
    product_id: int
    qty: int
    discount_pct: float = 0


class QuoteBody(BaseModel):
    customer_id: int | None = None
    lines: list[QuoteLine]
    note: str | None = None


class ChatMessage(BaseModel):
    thread_id: int | None = None
    message: str


class CompanyName(BaseModel):
    name: str


class RulesBody(BaseModel):
    sales_discount_max: float
    manager_discount_max: float
    min_margin_pct: float
    quote_valid_days: int


class TierBody(BaseModel):
    name: str
    min_qty: int
    discount_pct: float


class TiersBody(BaseModel):
    tiers: list[TierBody]


class GlossaryEntry(BaseModel):
    term: str
    meaning: str


class TemplateChoice(BaseModel):
    template: str


class PlanChoice(BaseModel):
    plan: str


class ConfirmProposal(BaseModel):
    proposal_id: str


class SubmitQuote(BaseModel):
    note: str | None = None


class Decision(BaseModel):
    note: str | None = None
    # {posisi baris: diskon baru}; hanya untuk persetujuan
    discounts: dict[str, float] | None = None


def _lines(body: QuoteBody) -> list[dict]:
    return [line.model_dump() for line in body.lines]


@app.get("/api/health")
def health():
    return {"ok": True}


def _login_response(conn, response: Response, user_id) -> dict:
    token = auth.start_session(conn, user_id)
    set_session_cookie(response, token)
    return public_user(auth.user_for(conn, token))


@app.post("/api/auth/signup")
def signup(body: Signup, response: Response, conn=Depends(database)):
    user = run(auth.signup, conn, body.company, body.name, body.email, body.password)
    log.info("Tenant baru dibuat oleh %s", user["id"])
    return _login_response(conn, response, user["id"])


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response, conn=Depends(database)):
    user = run(auth.authenticate, conn, body.email, body.password, ip=client_ip(request))
    return _login_response(conn, response, user["id"])


@app.post("/api/auth/logout")
def logout(response: Response, conn=Depends(database), niaga_session: str | None = Cookie(None)):
    auth.end_session(conn, niaga_session)
    response.delete_cookie(SESSION_COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return public_user(user)


@app.get("/api/team")
def team(user=Depends(current_user), conn=Depends(database)):
    members = run(auth.team, conn, user)
    return {"members": [{**m, "id": str(m["id"])} for m in members]}


@app.post("/api/team/invites")
def invite(body: InviteRequest, user=Depends(current_user), conn=Depends(database)):
    token = run(auth.create_invite, conn, user, body.role)
    return {"token": token, "role": body.role, "expires_in_days": auth.INVITE_DAYS}


@app.patch("/api/team/{member_id}")
def update_member(member_id: str, body: MemberUpdate, user=Depends(current_user), conn=Depends(database)):
    run(auth.set_disabled, conn, user, member_id, body.disabled)
    return {"ok": True}


@app.get("/api/invites/{token}")
def invite_info(token: str, conn=Depends(database)):
    return run(auth.invite_info, conn, token)


@app.post("/api/invites/{token}/accept")
def accept_invite(token: str, body: AcceptInvite, response: Response, conn=Depends(database)):
    user = run(auth.accept_invite, conn, token, body.name, body.email, body.password)
    return _login_response(conn, response, user["id"])


@app.get("/api/overview")
def overview(user=Depends(current_user), conn=Depends(database)):
    """Ringkasan isi tenant untuk halaman beranda. Semua hitungan berjalan di bawah RLS."""
    with as_tenant(conn, user["tenant_id"]):
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM products) AS products, "
            "(SELECT count(*) FROM customers) AS customers, "
            "(SELECT count(*) FROM regions) AS regions, "
            "(SELECT count(*) FROM invoices) AS invoices, "
            "(SELECT count(*) FROM users) AS members"
        ).fetchone()
        rules = conn.execute(
            "SELECT sales_discount_max, manager_discount_max, min_margin_pct, quote_valid_days "
            "FROM tenant_settings"
        ).fetchone()
        tiers = conn.execute(
            "SELECT name, min_qty, discount_pct FROM price_tiers ORDER BY min_qty"
        ).fetchall()
    return {
        "counts": counts,
        "settings": {k: float(v) for k, v in rules.items()} if rules else None,
        "price_tiers": [{**t, "discount_pct": float(t["discount_pct"])} for t in tiers],
        "onboarding": settings.onboarding(conn, user),
    }


# ---------------------------------------------------------------- pengaturan perusahaan (owner)

@app.get("/api/settings")
def get_settings(user=Depends(current_user), conn=Depends(database)):
    return settings.get(conn, user)


@app.put("/api/settings/company")
def rename_company(body: CompanyName, user=Depends(current_user), conn=Depends(database)):
    return settings.rename(conn, user, body.name)


@app.put("/api/settings/rules")
def save_rules(body: RulesBody, user=Depends(current_user), conn=Depends(database)):
    return settings.save_rules(conn, user, body.model_dump())


@app.put("/api/settings/tiers")
def save_tiers(body: TiersBody, user=Depends(current_user), conn=Depends(database)):
    return settings.save_tiers(conn, user, [t.model_dump() for t in body.tiers])


@app.post("/api/settings/template")
def apply_template(body: TemplateChoice, user=Depends(current_user), conn=Depends(database)):
    return settings.apply_template(conn, user, body.template)


@app.post("/api/settings/glossary")
def add_term(body: GlossaryEntry, user=Depends(current_user), conn=Depends(database)):
    return settings.add_term(conn, user, body.term, body.meaning)


@app.post("/api/settings/glossary/import")
def import_glossary(body: CsvUpload, user=Depends(current_user), conn=Depends(database)):
    return settings.import_glossary(conn, user, body.csv)


@app.put("/api/settings/glossary/{term_id}")
def update_term(term_id: int, body: GlossaryEntry, user=Depends(current_user), conn=Depends(database)):
    return settings.update_term(conn, user, term_id, body.term, body.meaning)


@app.delete("/api/settings/glossary/{term_id}")
def delete_term(term_id: int, user=Depends(current_user), conn=Depends(database)):
    return settings.delete_term(conn, user, term_id)


@app.post("/api/onboarding/close")
def close_onboarding(user=Depends(current_user), conn=Depends(database)):
    settings.close_onboarding(conn, user)
    return {"ok": True}


# ---------------------------------------------------------------- paket dan pemakaian LLM

@app.get("/api/quota")
def get_quota(user=Depends(current_user), conn=Depends(database)):
    return usage.quota(conn, user)


@app.get("/api/usage")
def get_usage(user=Depends(current_user), conn=Depends(database)):
    return usage.report(conn, user)


@app.put("/api/plan")
def change_plan(body: PlanChoice, user=Depends(current_user), conn=Depends(database)):
    """Simulasi langganan: tidak ada pembayaran."""
    return usage.change_plan(conn, user, body.plan)


# ---------------------------------------------------------------- katalog

@app.get("/api/products")
def products(q: str = "", user=Depends(current_user), conn=Depends(database)):
    return {"products": catalog.list_products(conn, user, q)}


@app.post("/api/products/import")
def import_products(body: CsvUpload, user=Depends(current_user), conn=Depends(database)):
    return catalog.import_products(conn, user, body.csv)


@app.get("/api/customers")
def customers(q: str = "", user=Depends(current_user), conn=Depends(database)):
    return {"customers": catalog.list_customers(conn, user, q)}


@app.post("/api/customers/import")
def import_customers(body: CsvUpload, user=Depends(current_user), conn=Depends(database)):
    return catalog.import_customers(conn, user, body.csv)


# ---------------------------------------------------------------- penawaran

@app.post("/api/quotes/preview")
def preview_quote(body: QuoteBody, user=Depends(current_user), conn=Depends(database)):
    return quotes.preview(conn, user, body.customer_id, _lines(body))


@app.get("/api/quotes")
def list_quotes(user=Depends(current_user), conn=Depends(database)):
    return {"quotes": quotes.list_quotes(conn, user)}


@app.post("/api/quotes")
def create_quote(body: QuoteBody, user=Depends(current_user), conn=Depends(database)):
    return quotes.create(conn, user, body.customer_id, _lines(body), body.note)


@app.get("/api/quotes/{quote_id}")
def get_quote(quote_id: int, user=Depends(current_user), conn=Depends(database)):
    return quotes.get(conn, user, quote_id)


@app.put("/api/quotes/{quote_id}")
def update_quote(quote_id: int, body: QuoteBody, user=Depends(current_user), conn=Depends(database)):
    return quotes.update(conn, user, quote_id, body.customer_id, _lines(body), body.note)


@app.delete("/api/quotes/{quote_id}")
def delete_quote(quote_id: int, user=Depends(current_user), conn=Depends(database)):
    quotes.delete(conn, user, quote_id)
    return {"ok": True}


@app.post("/api/quotes/{quote_id}/submit")
def submit_quote(quote_id: int, body: SubmitQuote, user=Depends(current_user), conn=Depends(database)):
    return workflow.submit(conn, user, quote_id, body.note)


@app.post("/api/quotes/{quote_id}/approve")
def approve_quote(quote_id: int, body: Decision, user=Depends(current_user), conn=Depends(database)):
    return workflow.approve(conn, user, quote_id, body.discounts, body.note)


@app.post("/api/quotes/{quote_id}/reject")
def reject_quote(quote_id: int, body: Decision, user=Depends(current_user), conn=Depends(database)):
    return workflow.reject(conn, user, quote_id, body.note)


@app.post("/api/quotes/{quote_id}/share")
def share_quote(quote_id: int, user=Depends(current_user), conn=Depends(database)):
    return workflow.share(conn, user, quote_id)


@app.get("/api/approvals")
def approvals(user=Depends(current_user), conn=Depends(database)):
    return {"quotes": workflow.queue(conn, user)}


@app.get("/api/approvals/count")
def approvals_count(user=Depends(current_user), conn=Depends(database)):
    return {"count": workflow.pending_count(conn, user)}


def _pdf_response(quote: dict, inline: bool) -> RawResponse:
    filename = f"{quote['number']}.pdf"
    return RawResponse(
        pdf.render(quote), media_type="application/pdf",
        headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{filename}"',
                 "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"},
    )


@app.get("/api/quotes/{quote_id}/pdf")
def quote_pdf(quote_id: int, user=Depends(current_user), conn=Depends(database)):
    return _pdf_response(workflow.internal_pdf_data(conn, user, quote_id), inline=False)


# Link pelanggan: tanpa login. Token acak 43 karakter adalah satu-satunya kunci.
@app.get("/api/public/quotes/{token}")
def public_quote(token: str, conn=Depends(database)):
    return workflow.public_quote(conn, token)


@app.get("/api/public/quotes/{token}/pdf")
def public_quote_pdf(token: str, download: bool = False, conn=Depends(database)):
    return _pdf_response(workflow.public_quote(conn, token, count_view=False), inline=not download)


# ---------------------------------------------------------------- data penjualan dan analitik

@app.post("/api/invoices/import")
def import_invoices(body: CsvUpload, user=Depends(current_user), conn=Depends(database)):
    return sales_data.import_invoices(conn, user, body.csv)


@app.post("/api/targets/import")
def import_targets(body: CsvUpload, user=Depends(current_user), conn=Depends(database)):
    return sales_data.import_targets(conn, user, body.csv)


@app.get("/api/analytics/dashboard")
def analytics_dashboard(user=Depends(current_user), conn=Depends(database)):
    return analytics.dashboard(conn, user)


@app.get("/api/analytics/schema")
def analytics_schema(user=Depends(current_user)):
    """Skema view analitik untuk klien luar yang menulis SQL sendiri (server MCP)."""
    analytics.require_analytics(user)
    return {"schema": analytics.SCHEMA, "notes": analytics.SQL_NOTES}


@app.post("/api/analytics/sql")
def analytics_sql(body: SqlRequest, user=Depends(current_user), conn=Depends(database)):
    """SQL dari klien luar melewati validator, role read-only, dan view per tenant yang sama dengan Tanya data."""
    return analytics.run_sql(conn, user, body.sql)


# ---------------------------------------------------------------- kunci API (MCP)

@app.get("/api/keys")
def list_keys(user=Depends(current_user), conn=Depends(database)):
    return {"keys": auth.list_keys(conn, user)}


@app.post("/api/keys")
def create_key(body: KeyRequest, user=Depends(current_user), conn=Depends(database)):
    return auth.create_key(conn, user, body.name)


@app.delete("/api/keys/{key_id}")
def revoke_key(key_id: str, user=Depends(current_user), conn=Depends(database)):
    auth.revoke_key(conn, user, key_id)
    return {"ok": True}


# ---------------------------------------------------------------- OAuth dan server MCP
# Metadata dilayani di /.well-known/* dan endpoint MCP di /mcp lewat rewrite Next.js.

class OAuthDecision(BaseModel):
    params: dict[str, str]
    approve: bool


@app.exception_handler(oauth.OAuthError)
async def oauth_error(request: Request, error: oauth.OAuthError):
    return JSONResponse({"error": error.code, "error_description": error.description},
                        status_code=error.status, headers={"Cache-Control": "no-store"})


async def form_body(request: Request) -> dict:
    """Body application/x-www-form-urlencoded; parameter ganda ditolak (RFC 6749)."""
    raw = await request.body()
    try:
        pairs = parse_qsl(raw.decode(), keep_blank_values=True, max_num_fields=20) if len(raw) <= 10_000 else None
    except ValueError:
        pairs = None
    if pairs is None or len(dict(pairs)) != len(pairs):
        raise oauth.OAuthError("invalid_request", "Isi permintaan tidak valid")
    return dict(pairs)


@app.get("/api/oauth/protected-resource")
def oauth_protected_resource():
    return oauth.protected_resource()


@app.get("/api/oauth/server-metadata")
def oauth_server_metadata():
    return oauth.server_metadata()


@app.post("/api/oauth/register", status_code=201)
def oauth_register(body: dict):
    return JSONResponse(oauth.register(body), status_code=201, headers={"Cache-Control": "no-store"})


@app.post("/api/oauth/token")
def oauth_token(form=Depends(form_body), conn=Depends(database)):
    return JSONResponse(oauth.token(conn, form), headers={"Cache-Control": "no-store"})


@app.post("/api/oauth/revoke")
def oauth_revoke(form=Depends(form_body), conn=Depends(database)):
    oauth.revoke_token(conn, form.get("token"))
    return {}


@app.get("/api/oauth/request")
def oauth_request(request: Request, user=Depends(current_user)):
    return {**oauth.check_request(dict(request.query_params)), "user": public_user(user)}


@app.post("/api/oauth/decision")
def oauth_decision(body: OAuthDecision, user=Depends(current_user), conn=Depends(database)):
    return {"redirect": oauth.decide(conn, user, body.params, body.approve)}


@app.get("/api/oauth/connections")
def oauth_connections(user=Depends(current_user), conn=Depends(database)):
    return {"url": oauth.resource_url(), "connections": oauth.connections(conn, user)}


@app.delete("/api/oauth/connections/{grant_id}")
def oauth_disconnect(grant_id: str, user=Depends(current_user), conn=Depends(database)):
    oauth.disconnect(conn, user, grant_id)
    return {"ok": True}


class McpEndpoint:
    """Server MCP online (streamable HTTP, tanpa sesi). Setiap permintaan harus membawa token atau kunci."""

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        header = request.headers.get("authorization", "")
        try:
            user = await run_in_threadpool(self.user, header)
        except HTTPException as error:
            response = JSONResponse({"error": error.detail}, status_code=error.status_code)
            return await response(scope, receive, send)
        if not user:
            challenge = (f'Bearer resource_metadata="{oauth.public_url()}/.well-known/oauth-protected-resource/mcp", '
                         f'scope="{oauth.SCOPE}"')
            if header:
                challenge += ', error="invalid_token"'
            response = JSONResponse({"error": "invalid_token" if header else "unauthorized"}, status_code=401,
                                    headers={"WWW-Authenticate": challenge})
            return await response(scope, receive, send)
        if request.method != "POST":  # tidak ada stream dari server dan tidak ada sesi untuk dihapus
            return await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)
        import mcp_server  # dimuat saat dipakai supaya permintaan lain tidak menunggu paket mcp

        await mcp_server.handle(app, header, scope, receive, send)

    @staticmethod
    def user(header: str) -> dict | None:
        if not header.startswith("Bearer "):
            return None
        with connect() as conn:
            return bearer_user(conn, header, count=False)  # dihitung sekali, di rute API yang dipanggil tool


app.router.routes.append(Route("/api/mcp", McpEndpoint()))


# ---------------------------------------------------------------- asisten penawaran

_model_client = None


def model_client():
    """Klien Gemini dibuat sekali per proses. Tes mengganti dependency ini dengan model palsu."""
    global _model_client
    if _model_client is None:
        if not os.getenv("GEMINI_API_KEY"):
            raise HTTPException(503, "Asisten belum dikonfigurasi")
        _model_client = agent.create_client()
    return _model_client


@app.get("/api/chat/threads")
def chat_threads(user=Depends(current_user), conn=Depends(database)):
    return {"threads": chat.list_threads(conn, user)}


@app.get("/api/chat/threads/{thread_id}")
def chat_thread(thread_id: int, user=Depends(current_user), conn=Depends(database)):
    return chat.get_thread(conn, user, thread_id)


@app.delete("/api/chat/threads/{thread_id}")
def delete_chat_thread(thread_id: int, user=Depends(current_user), conn=Depends(database)):
    chat.delete_thread(conn, user, thread_id)
    return {"ok": True}


@app.post("/api/chat")
def chat_send(body: ChatMessage, user=Depends(current_user), conn=Depends(database),
              client=Depends(model_client)):
    return chat.send(conn, client, user, body.thread_id, body.message)


@app.post("/api/chat/threads/{thread_id}/confirm")
def chat_confirm(thread_id: int, body: ConfirmProposal, user=Depends(current_user), conn=Depends(database)):
    return chat.confirm(conn, user, thread_id, body.proposal_id)


# ---------------------------------------------------------------- analitik chat

@app.get("/api/analytics/threads")
def analytics_threads(user=Depends(current_user), conn=Depends(database)):
    return {"threads": chat.list_threads(conn, user, "analytics")}


@app.get("/api/analytics/threads/{thread_id}")
def analytics_thread(thread_id: int, user=Depends(current_user), conn=Depends(database)):
    return chat.get_thread(conn, user, thread_id, "analytics")


@app.delete("/api/analytics/threads/{thread_id}")
def delete_analytics_thread(thread_id: int, user=Depends(current_user), conn=Depends(database)):
    chat.delete_thread(conn, user, thread_id, "analytics")
    return {"ok": True}


@app.post("/api/analytics/ask")
def analytics_ask(body: ChatMessage, user=Depends(current_user), conn=Depends(database),
                  client=Depends(model_client)):
    return chat.ask(conn, client, user, body.thread_id, body.message)
