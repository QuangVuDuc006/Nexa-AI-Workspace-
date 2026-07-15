"""Compare legacy serial and concurrent chat-context preparation on real app data."""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from services.chat_context_pipeline import build_chat_context, build_chat_context_serial
from services.database import SessionLocal, db_session


def percentile(values, percentile_value):
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[percentile_value - 1]


def measure(builder, common, iterations):
    latencies = []
    result = None

    for _ in range(iterations):
        db = db_session()
        started_at = time.perf_counter()
        try:
            result = builder(db=db, **common)
            latencies.append((time.perf_counter() - started_at) * 1000)
        finally:
            # The benchmark should not alter document last-used timestamps.
            db.rollback()
            db.close()
            SessionLocal.remove()

    return latencies, result


def print_stats(name, latencies):
    print(
        f"{name}: p50={statistics.median(latencies):.2f} ms "
        f"p95={percentile(latencies, 95):.2f} ms "
        f"min={min(latencies):.2f} ms max={max(latencies):.2f} ms"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--conversation-id", required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--document-id", action="append", default=[])
    parser.add_argument("--iterations", type=int, default=20)
    args = parser.parse_args()

    if args.iterations < 2:
        parser.error("--iterations must be at least 2")

    app = create_app()
    common = {
        "user_id": args.user_id,
        "conversation_id": args.conversation_id,
        "user_message": args.query,
        "settings": app.config["APP_SETTINGS"],
        "document_ids": args.document_id,
    }

    with app.app_context():
        # Warm both paths so database and HTTP connection setup are not counted.
        measure(build_chat_context_serial, common, 1)
        measure(build_chat_context, common, 1)
        serial_latencies, serial_result = measure(build_chat_context_serial, common, args.iterations)
        parallel_latencies, parallel_result = measure(build_chat_context, common, args.iterations)

    print_stats("serial_baseline", serial_latencies)
    print_stats("parallel_context", parallel_latencies)
    speedup = statistics.median(serial_latencies) / max(statistics.median(parallel_latencies), 0.001)
    print(f"median_speedup={speedup:.2f}x")
    print(
        "result_parity="
        f"{serial_result['context_message'] == parallel_result['context_message'] and serial_result['rag_context'] == parallel_result['rag_context']}"
    )


if __name__ == "__main__":
    main()
