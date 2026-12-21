"""Pemeriksa SQL untuk analitik. Lapisan pertama dari tiga; dua lainnya ada di database.

Lapisan:
  1. Di sini: SQL diurai (sqlglot, bukan regex). Hanya satu SELECT, hanya view di skema analytics,
     hanya fungsi dari daftar izin, tanpa SELECT INTO atau FOR UPDATE. LIMIT dipasang paksa.
  2. Database: dijalankan sebagai role app_analytics yang hanya punya SELECT pada view analytics,
     di transaksi READ ONLY dengan statement_timeout.
  3. Setiap view menyaring current_tenant(), jadi query tanpa WHERE pun hanya melihat tenant sendiri.

Daftar izin fungsi penting: set_config() atau current_setting() bisa dipakai untuk mengganti atau
membaca tenant aktif, dan pg_sleep() untuk menahan koneksi. Fungsi yang tidak dikenal selalu ditolak.
"""

import logging

import sqlglot
from sqlglot import exp

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # peringatan sintaks tak dikenal tidak perlu di log

MAX_SQL = 4000
MAX_ROWS = 500

VIEWS = {"sales_lines", "invoices", "sales_targets", "products", "customers", "quotes"}

# Nama kelas node sqlglot untuk fungsi yang aman (agregat, tanggal, teks, angka, window).
ALLOWED_FUNCTIONS = {
    "Sum", "Count", "Avg", "Min", "Max", "Stddev", "StddevPop", "StddevSamp", "Variance", "Median",
    "PercentileCont", "PercentileDisc", "GroupConcat", "ArrayAgg", "CountIf",
    "Round", "Floor", "Ceil", "Abs", "Sqrt", "Pow", "Ln", "Log", "Exp", "Sign", "Mod",
    "Coalesce", "Nullif", "Greatest", "Least", "Case", "If", "Cast", "TryCast",
    "Lower", "Upper", "Trim", "Length", "Substring", "Left", "Right", "Concat", "ConcatWs", "Initcap",
    "Replace", "StrPosition", "Lpad", "Rpad",
    "Extract", "TimestampTrunc", "DateTrunc", "TimeToStr", "CurrentDate", "CurrentTimestamp",
    "DateAdd", "DateSub", "DateDiff", "Interval", "ToChar", "MakeInterval", "Age",
    "Rank", "DenseRank", "RowNumber", "Lag", "Lead", "FirstValue", "LastValue", "Ntile", "PercentRank",
    "CumeDist", "Exists", "StrToDate", "DateFromParts", "LogicalOr", "LogicalAnd", "Array",
    "RegexpLike", "RegexpILike",
}
# Fungsi yang diurai sebagai Anonymous (tanpa kelas khusus) tetapi aman.
ALLOWED_ANONYMOUS = {"date_part", "to_char", "age", "make_date", "split_part", "btrim", "position",
                     "justify_interval", "width_bucket", "now"}

STATEMENTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class SqlRejected(ValueError):
    """SQL ditolak; pesan aman untuk ditampilkan ke model dan pengguna."""


def _function_name(node: exp.Func) -> str:
    return node.name.lower() if isinstance(node, exp.Anonymous) else type(node).__name__


def check(sql: str) -> str:
    """Kembalikan SQL yang aman dijalankan (dengan LIMIT), atau lempar SqlRejected."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        raise SqlRejected("SQL kosong.")
    if len(sql) > MAX_SQL:
        raise SqlRejected(f"SQL terlalu panjang (maksimal {MAX_SQL} karakter).")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise SqlRejected(f"SQL tidak bisa diurai: {str(e).splitlines()[0][:200]}") from e
    if len(statements) != 1:
        raise SqlRejected("Hanya satu perintah SELECT yang boleh dijalankan.")
    tree = statements[0]
    if not isinstance(tree, STATEMENTS):
        raise SqlRejected("Hanya perintah SELECT yang boleh dijalankan.")

    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for node in tree.walk():
        if isinstance(node, (exp.Into, exp.Lock)):
            raise SqlRejected("SELECT INTO dan FOR UPDATE tidak diizinkan.")
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
                             exp.Alter, exp.Command, exp.Set, exp.Copy)):
            raise SqlRejected("Hanya perintah SELECT yang boleh dijalankan.")
        if isinstance(node, exp.Table):
            if not isinstance(node.this, exp.Identifier):
                raise SqlRejected("Fungsi di dalam FROM tidak diizinkan.")
            name, schema = node.name.lower(), node.db.lower()
            if node.catalog or (schema and schema != "analytics"):
                raise SqlRejected(f"Tabel {node.sql()} tidak diizinkan. Pakai view analitik saja.")
            if not schema and name in ctes:
                continue
            if name not in VIEWS:
                raise SqlRejected(f"Tabel {name} tidak ada. View yang tersedia: {', '.join(sorted(VIEWS))}.")
        elif isinstance(node, exp.Func) and not isinstance(node, exp.Connector):  # AND/OR juga kelas Func di sqlglot
            name = _function_name(node)
            allowed = name in ALLOWED_ANONYMOUS if isinstance(node, exp.Anonymous) else name in ALLOWED_FUNCTIONS
            if not allowed:
                shown = node.name if isinstance(node, exp.Anonymous) else node.sql_name().lower()
                raise SqlRejected(f"Fungsi {shown} tidak diizinkan.")

    limit = tree.args.get("limit")
    value = limit.expression if limit is not None else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= MAX_ROWS):
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect="postgres")
