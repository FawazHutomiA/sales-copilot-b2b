"""Evals Tom Niaga dengan Gemini asli. Jalankan dari akar repository:

    api/.venv/bin/python evals/run.py                      semua suite
    api/.venv/bin/python evals/run.py --suite sql policy   suite tertentu
    api/.venv/bin/python evals/run.py --case sql-07        satu kasus
    api/.venv/bin/python evals/run.py --resume             lanjutkan hasil terakhir yang terputus
    api/.venv/bin/python evals/run.py --baseline           simpan ringkasan ke evals/baseline.json

PERINGATAN: mengosongkan DATABASE_URL. Menolak berjalan jika ada perusahaan sungguhan.
"""

import argparse
import json
import logging
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import harness  # noqa: E402
import suites  # noqa: E402

RESULTS = ROOT / "results"


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals Tom Niaga")
    parser.add_argument("--suite", nargs="+", choices=list(suites.SUITES), default=list(suites.SUITES))
    parser.add_argument("--case", nargs="+", help="ID kasus")
    parser.add_argument("--resume", action="store_true", help="pakai lagi kasus yang sudah dinilai di hasil terakhir")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--rpm", type=int, default=14, help="batas panggilan model per menit (gratis: 15)")
    parser.add_argument("--baseline", action="store_true")
    options = parser.parse_args()
    if options.baseline and (options.case or set(options.suite) != set(suites.SUITES)):
        parser.error("--baseline hanya untuk semua suite")
    harness.Recorder.pace.limit = options.rpm
    logging.disable(logging.CRITICAL)
    RESULTS.mkdir(exist_ok=True)

    selected = [c for c in suites.all_cases() if c["suite"] in options.suite and (not options.case or c["id"] in options.case)]
    if not selected:
        parser.error("tidak ada kasus yang cocok")
    path, rows = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}.json", {}
    if options.resume:
        previous = sorted(RESULTS.glob("*.json"))
        if not previous:
            parser.error("belum ada hasil untuk dilanjutkan")
        path = previous[-1]
        rows = {r["id"]: r for r in json.loads(path.read_text())["rows"] if r.get("ok") is not None}
    todo = [c for c in selected if c["id"] not in rows]
    print(f"{len(todo)} kasus, {len(rows)} sudah dinilai → {path.relative_to(ROOT.parent)}", flush=True)

    def save() -> dict:
        ordered = [rows[c["id"]] for c in suites.all_cases() if c["id"] in rows]
        report = {"model": harness.agent.MODEL, "finished": f"{datetime.now():%Y-%m-%d %H:%M}",
                  "summary": suites.summarize(ordered), "rows": ordered}
        path.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str))
        return report

    def one(case: dict) -> dict:
        started = time.perf_counter()
        base = {"id": case["id"], "suite": case["suite"]}
        try:
            row = suites.SUITES[case["suite"]].run(world, case)
        except harness.ModelUnavailable as e:
            return {**base, "ok": None, "problems": [f"model tidak tersedia: {e}"]}
        except Exception as e:  # kesalahan kode evals: tidak dinilai, bukan dianggap gagal model
            return {**base, "ok": None, "problems": [f"{type(e).__name__}: {e}"], "traceback": traceback.format_exc()}
        return {**base, **row, "ok": not row["problems"], "elapsed": round(time.perf_counter() - started, 1)}

    if todo:
        world = harness.World()
        try:
            with ThreadPoolExecutor(options.workers) as pool:
                for future in as_completed([pool.submit(one, c) for c in todo]):
                    row = future.result()
                    rows[row["id"]] = row
                    mark = {True: "ok   ", False: "GAGAL", None: "?    "}[row["ok"]]
                    print(mark, row["id"], "; ".join(row["problems"])[:300], flush=True)
                    save()
            for problem in suites.database_problems(world, rows.values()):
                print("INVARIAN DILANGGAR:", problem)
                rows["db-invarian"] = {"id": "db-invarian", "suite": "security", "ok": False, "problems": [problem]}
        finally:
            world.close()
    report = save()
    if "db-invarian" in rows:
        report["summary"]["invariants_broken"] = rows["db-invarian"]["problems"]
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    pending = [r["id"] for r in rows.values() if r["ok"] is None]
    if pending:
        print(f"{len(pending)} kasus belum dinilai. Lanjutkan dengan --resume.")
        return 2
    if options.baseline:
        failed = {r["id"]: r["problems"] for r in rows.values() if not r["ok"]}
        (ROOT / "baseline.json").write_text(json.dumps(
            {"model": report["model"], "finished": report["finished"], **report["summary"], "failed": failed},
            ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
