from flask import Blueprint, Response, current_app, jsonify, stream_with_context

from services.ai.conversation_summary import schedule_conversation_summary
from services.ai.errors import AIProviderError, UpstreamAPIError
from services.auth import login_required
from services.database import db_session
from services.chat_context_pipeline import build_chat_context, schedule_auto_memory
from services.http import error_response
from services.memory_service import MemoryValidationError, create_memory, detect_explicit_memory
from services.persistence import serialize_conversation, serialize_message, update_assistant_message
from services.rag.citations import select_cited_sources
from services.security import csrf_protect, rate_limit
from services.storage_safety import StorageQuotaError

from .common import (
    ConversationQuotaError,
    db_user,
    json_stream_event,
    parse_chat_payload,
    prepare_persisted_chat,
    provider_error_response,
    selected_chat_router,
)


def log_memory_debug(deps, message, extra):
    if not deps.settings.memory_debug_enabled:
        return

    current_app.logger.warning(message, extra=extra)


def capture_explicit_memory(db, user_id, message):
    memory_value = detect_explicit_memory(message)

    if not memory_value:
        return None

    try:
        return create_memory(user_id, "", memory_value, "explicit", 1.0, 1, db=db)
    except MemoryValidationError:
        return None


def trigger_conversation_summary(user_id, conversation, chat_router, provider_id, model):
    return schedule_conversation_summary(
        user_id,
        conversation.id,
        chat_router,
        provider_id,
        model,
        message_count=len(conversation.messages),
        summary_message_count=getattr(conversation, "summary_message_count", 0),
    )


def serialize_message_with_citations(message, citations=None):
    payload = serialize_message(message)
    payload["citations"] = citations or []
    return payload


def serialize_conversation_with_message_citations(conversation, assistant_message_id, citations):
    payload = serialize_conversation(conversation, include_messages=True)

    for message in payload.get("messages", []):
        if message.get("id") == assistant_message_id:
            message["citations"] = citations or []

    return payload


def create_chat_blueprint(deps):
    bp = Blueprint("chat_routes", __name__)

    @bp.post("/chat")
    @bp.post("/api/chat")
    @login_required
    @csrf_protect
    @rate_limit("chat")
    def chat():
        db = db_session()
        user = db_user(db)

        try:
            payload = parse_chat_payload(deps, db, user.id)
            log_memory_debug(
                deps,
                "memory_debug chat incoming",
                {
                    "conversation_id": payload["conversation_id"],
                    "user_message_id": payload["user_message_id"],
                    "assistant_message_id": payload["assistant_message_id"],
                    "message_length": len(payload["message"]),
                },
            )
            explicit_memory = capture_explicit_memory(db, user.id, payload["message"])
            chat_router, provider_id, model = selected_chat_router(deps, db, user.id)
            prepared_context = build_chat_context(
                db=db,
                user_id=user.id,
                conversation_id=payload["conversation_id"],
                user_message=payload["message"],
                settings=deps.settings,
                document_ids=payload["attached_document_ids"],
                explicit_memory_value=getattr(explicit_memory, "value", ""),
            )
            rag_context = prepared_context["rag_context"]
            provider_messages = prepared_context["messages"]
            log_memory_debug(
                deps,
                "memory_debug chat provider_context",
                {
                    "conversation_id": payload["conversation_id"],
                    "context_length": sum(len(str(message["content"])) for message in provider_messages),
                    "rag_chunk_count": len(rag_context["chunks"]),
                },
            )
            stream = chat_router.prepare_stream(
                provider_id,
                provider_messages,
                model,
                payload["attachments"],
            )
            payload["provider"] = stream.provider
            payload["model"] = stream.model
            conversation, user_message, assistant_message = prepare_persisted_chat(deps, payload, db, user.id)
            db.flush()
            log_memory_debug(
                deps,
                "memory_debug chat resolved_conversation",
                {
                    "incoming_conversation_id": payload["conversation_id"],
                    "resolved_conversation_id": conversation.id,
                    "persisted_message_count": len(conversation.messages),
                },
            )
            db.commit()
            schedule_auto_memory(user.id)
            reply_parts = []

            for chunk in stream.chunks:
                if chunk:
                    reply_parts.append(chunk)

            reply, cited_sources = select_cited_sources("".join(reply_parts), rag_context["citations"])
            assistant = update_assistant_message(
                db,
                user.id,
                assistant_message.id,
                reply,
                stream.provider,
                stream.model,
                citations=cited_sources,
            )
            db.commit()
            trigger_conversation_summary(user.id, conversation, chat_router, provider_id, model)
            log_memory_debug(
                deps,
                "memory_debug chat assistant_persisted",
                {
                    "conversation_id": conversation.id,
                    "assistant_message_id": assistant_message.id,
                    "reply_length": len(reply),
                },
            )
            return jsonify({
                "reply": reply,
                "provider": stream.provider,
                "model": stream.model,
                "conversation": serialize_conversation_with_message_citations(
                    conversation,
                    assistant.id,
                    cited_sources,
                ),
                "user_message": serialize_message(user_message),
                "assistant_message": serialize_message_with_citations(assistant, cited_sources),
                "citations": cited_sources,
            })
        except StorageQuotaError as error:
            db.rollback()
            return error_response(403, "upload_quota_exceeded", str(error))
        except ConversationQuotaError as error:
            db.rollback()
            return error_response(403, "conversation_quota_exceeded", str(error))
        except ValueError as error:
            db.rollback()
            return error_response(422, "invalid_request", str(error))
        except PermissionError:
            db.rollback()
            return error_response(403, "forbidden", "You cannot access this conversation.")
        except AIProviderError as error:
            db.rollback()
            return provider_error_response(error)
        except Exception as error:
            db.rollback()
            current_app.logger.exception("AI provider request failed")
            wrapped = UpstreamAPIError("AI provider request failed.", details=str(error))
            return provider_error_response(wrapped)

    @bp.post("/chat/stream")
    @bp.post("/api/chat/stream")
    @login_required
    @csrf_protect
    @rate_limit("stream")
    def chat_stream():
        db = db_session()
        user = db_user(db)

        try:
            payload = parse_chat_payload(deps, db, user.id)
            log_memory_debug(
                deps,
                "memory_debug stream incoming",
                {
                    "conversation_id": payload["conversation_id"],
                    "user_message_id": payload["user_message_id"],
                    "assistant_message_id": payload["assistant_message_id"],
                    "message_length": len(payload["message"]),
                },
            )
            explicit_memory = capture_explicit_memory(db, user.id, payload["message"])
            chat_router, provider_id, model = selected_chat_router(deps, db, user.id)
            prepared_context = build_chat_context(
                db=db,
                user_id=user.id,
                conversation_id=payload["conversation_id"],
                user_message=payload["message"],
                settings=deps.settings,
                document_ids=payload["attached_document_ids"],
                explicit_memory_value=getattr(explicit_memory, "value", ""),
            )
            rag_context = prepared_context["rag_context"]
            provider_messages = prepared_context["messages"]
            log_memory_debug(
                deps,
                "memory_debug stream provider_context",
                {
                    "conversation_id": payload["conversation_id"],
                    "context_length": sum(len(str(message["content"])) for message in provider_messages),
                    "rag_chunk_count": len(rag_context["chunks"]),
                },
            )
            stream = chat_router.prepare_stream(
                provider_id,
                provider_messages,
                model,
                payload["attachments"],
            )
            payload["provider"] = stream.provider
            payload["model"] = stream.model
            conversation, user_message, assistant_message = prepare_persisted_chat(deps, payload, db, user.id)
            db.flush()
            log_memory_debug(
                deps,
                "memory_debug stream resolved_conversation",
                {
                    "incoming_conversation_id": payload["conversation_id"],
                    "resolved_conversation_id": conversation.id,
                    "persisted_message_count": len(conversation.messages),
                },
            )
            db.commit()
            schedule_auto_memory(user.id)
        except StorageQuotaError as error:
            db.rollback()
            return error_response(403, "upload_quota_exceeded", str(error))
        except ConversationQuotaError as error:
            db.rollback()
            return error_response(403, "conversation_quota_exceeded", str(error))
        except ValueError as error:
            db.rollback()
            return error_response(422, "invalid_request", str(error))
        except PermissionError:
            db.rollback()
            return error_response(403, "forbidden", "You cannot access this conversation.")
        except AIProviderError as error:
            db.rollback()
            return provider_error_response(error)

        def generate():
            from flask import current_app

            reply_parts = []

            try:
                yield json_stream_event({
                    "type": "meta",
                    "provider": stream.provider,
                    "model": stream.model,
                    "conversationId": conversation.id,
                    "userMessageId": user_message.id,
                    "assistantMessageId": assistant_message.id,
                    "conversation": serialize_conversation_with_message_citations(
                        conversation,
                        assistant_message.id,
                        [],
                    ),
                    "citations": [],
                })

                for text_chunk in stream.chunks:
                    if text_chunk:
                        reply_parts.append(text_chunk)
                        yield json_stream_event({"type": "token", "text": text_chunk})

                reply, cited_sources = select_cited_sources("".join(reply_parts), rag_context["citations"])
                persisted_db = db_session()
                try:
                    persisted_assistant = update_assistant_message(
                        persisted_db,
                        user.id,
                        assistant_message.id,
                        reply,
                        stream.provider,
                        stream.model,
                        citations=cited_sources,
                    )
                    persisted_db.commit()
                    trigger_conversation_summary(
                        user.id,
                        persisted_assistant.conversation,
                        chat_router,
                        provider_id,
                        model,
                    )
                finally:
                    persisted_db.close()
                log_memory_debug(
                    deps,
                    "memory_debug stream assistant_persisted",
                    {
                        "conversation_id": conversation.id,
                        "assistant_message_id": assistant_message.id,
                        "reply_length": len(reply),
                    },
                )
                yield json_stream_event({
                    "type": "done",
                    "provider": stream.provider,
                    "model": stream.model,
                    "assistantMessageId": assistant_message.id,
                    "reply": reply,
                    "citations": cited_sources,
                })
            except GeneratorExit:
                persisted_db = db_session()
                update_assistant_message(
                    persisted_db,
                    user.id,
                    assistant_message.id,
                    "".join(reply_parts) or "Generation stopped.",
                    stream.provider,
                    stream.model,
                    is_stopped=True,
                )
                persisted_db.commit()
                raise
            except AIProviderError as error:
                current_app.logger.warning("AI provider streaming failed", extra={"code": error.code, "provider": error.provider})
                persisted_db = db_session()
                update_assistant_message(
                    persisted_db,
                    user.id,
                    assistant_message.id,
                    error.message,
                    stream.provider,
                    stream.model,
                    is_error=True,
                )
                persisted_db.commit()
                yield json_stream_event({"type": "error", **error.to_dict()})
            except Exception as error:
                current_app.logger.exception("AI provider streaming request failed")
                wrapped = UpstreamAPIError("AI provider request failed.", details=str(error))
                persisted_db = db_session()
                update_assistant_message(
                    persisted_db,
                    user.id,
                    assistant_message.id,
                    wrapped.message,
                    stream.provider,
                    stream.model,
                    is_error=True,
                )
                persisted_db.commit()
                yield json_stream_event({"type": "error", **wrapped.to_dict()})

        return Response(stream_with_context(generate()), mimetype="application/x-ndjson")

    return bp
