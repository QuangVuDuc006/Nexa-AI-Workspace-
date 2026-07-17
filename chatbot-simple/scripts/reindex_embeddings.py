"""Rebuild stored document embeddings after changing embedding provider or model."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", help="Restrict the re-index to one user.")
    parser.add_argument("--batch-size", type=int, default=50, help="Commit interval when --apply is set.")
    parser.add_argument("--apply", action="store_true", help="Write regenerated embeddings. Without this flag, only show scope.")
    args = parser.parse_args()

    from app import create_app
    from sqlalchemy import select
    from services.database import DocumentChunk, SessionLocal, db_session
    from services.rag.embedding_service import EmbeddingService, serialize_embedding
    from services.rag.vector_store import pgvector_enabled

    app = create_app()
    with app.app_context():
        settings = app.config["APP_SETTINGS"]
        db = db_session()
        try:
            stmt = select(DocumentChunk).order_by(DocumentChunk.user_id, DocumentChunk.document_id, DocumentChunk.chunk_index)
            if args.user_id:
                stmt = stmt.where(DocumentChunk.user_id == str(args.user_id))
            chunks = list(db.scalars(stmt).all())
            print(f"chunks={len(chunks)} provider={settings.embedding_provider} model={settings.embedding_model}")

            if not args.apply:
                print("Dry run only. Re-run with --apply after confirming provider credentials and expected cost.")
                return

            service = EmbeddingService.from_settings(settings)
            batch_size = max(1, int(args.batch_size or 50))
            vector_enabled = pgvector_enabled(db)
            updated = 0
            for chunk in chunks:
                vector = service.create_embedding(chunk.content)
                chunk.embedding = serialize_embedding(vector)
                chunk.embedding_vector = vector if vector_enabled else None
                updated += 1
                if updated % batch_size == 0:
                    db.commit()
                    print(f"reindexed={updated}")
            db.commit()
            print(f"reindexed={updated} complete")
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
            SessionLocal.remove()


if __name__ == "__main__":
    main()
