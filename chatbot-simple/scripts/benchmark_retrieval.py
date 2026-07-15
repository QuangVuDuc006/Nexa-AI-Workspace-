from __future__ import annotations

import argparse
import statistics
import time

from app import create_app
from services.database import db_session
from services.rag.embedding_service import EmbeddingService
from services.rag.vector_store import legacy_scored_document_chunks, pgvector_enabled, search_relevant_chunks


def timed(callable_):
    started = time.perf_counter()
    result = callable_()
    return result, (time.perf_counter() - started) * 1000


def summarize(label, timings, result_count):
    return {
        "label": label,
        "runs": len(timings),
        "result_count": result_count,
        "min_ms": round(min(timings), 3),
        "median_ms": round(statistics.median(timings), 3),
        "p95_ms": round(statistics.quantiles(timings, n=20)[18], 3) if len(timings) >= 20 else None,
        "max_ms": round(max(timings), 3),
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark legacy Python RAG retrieval against pgvector retrieval.")
    parser.add_argument("--user-id", required=True, help="User id whose documents should be searched.")
    parser.add_argument("--query", required=True, help="Search query to embed and retrieve.")
    parser.add_argument("--top-k", type=int, default=5, help="Top-K chunks to return.")
    parser.add_argument("--iterations", type=int, default=20, help="Measured iterations per retrieval mode.")
    args = parser.parse_args()

    app = create_app()

    with app.app_context():
        settings = app.config["APP_SETTINGS"]
        db = db_session()
        embedding = EmbeddingService.from_settings(settings).create_embedding(args.query)

        # Warm both paths once so connection setup and SQL compilation do not dominate the result.
        legacy_scored_document_chunks(db, args.user_id, embedding)
        search_relevant_chunks(db, args.user_id, embedding, args.top_k)

        legacy_timings = []
        legacy_result_count = 0
        for _ in range(max(1, args.iterations)):
            results, elapsed = timed(
                lambda: sorted(
                    [item for item in legacy_scored_document_chunks(db, args.user_id, embedding) if item["score"] > 0],
                    key=lambda item: item["score"],
                    reverse=True,
                )[: args.top_k]
            )
            legacy_result_count = len(results)
            legacy_timings.append(elapsed)

        pgvector_timings = []
        pgvector_result_count = 0
        for _ in range(max(1, args.iterations)):
            results, elapsed = timed(lambda: search_relevant_chunks(db, args.user_id, embedding, args.top_k))
            pgvector_result_count = len(results)
            pgvector_timings.append(elapsed)

        legacy = summarize("legacy_python_scan", legacy_timings, legacy_result_count)
        current = summarize(
            "pgvector_sql_search" if pgvector_enabled(db) else "configured_retrieval",
            pgvector_timings,
            pgvector_result_count,
        )
        speedup = legacy["median_ms"] / current["median_ms"] if current["median_ms"] else None

        print("Retrieval benchmark")
        print(f"user_id={args.user_id}")
        print(f"top_k={args.top_k}")
        print(f"query={args.query!r}")
        print(f"vector_store={'pgvector' if pgvector_enabled(db) else 'legacy/sqlite fallback'}")
        print("")
        for row in (legacy, current):
            p95 = f", p95={row['p95_ms']}ms" if row["p95_ms"] is not None else ""
            print(
                f"{row['label']}: median={row['median_ms']}ms, min={row['min_ms']}ms"
                f"{p95}, max={row['max_ms']}ms, results={row['result_count']}"
            )

        if speedup is not None:
            print(f"median_speedup={speedup:.2f}x")


if __name__ == "__main__":
    main()
