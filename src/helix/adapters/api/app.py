"""HTTP API v1 (ADR-0011): the only door to the rules; errors as RFC 9457 Problem Details."""

import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, Form, Header, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from helix.adapters.api.users import find_user
from helix.adapters.db.documents import (
    StaleDocumentError,
    list_document_rows,
    load_document_row,
)
from helix.adapters.db.extractions import latest_fields
from helix.adapters.db.idempotency import find_response, save_response
from helix.adapters.db.models import DocumentRow
from helix.adapters.db.payables import StalePayableError, list_payables, load_payable
from helix.adapters.export.payables_csv import payables_to_csv
from helix.adapters.ingestion.upload import MAX_BYTES, IngestionRejectedError, ingest_upload
from helix.application.approval import approval_limit
from helix.application.export_payable import export_payable
from helix.application.human_actions import (
    approve_payable,
    correct_document,
    refuse_payable,
    reject_document,
)
from helix.domain.audit import User
from helix.domain.document import DocumentKind, DocumentState
from helix.domain.errors import IllegalTransitionError, InvariantViolationError
from helix.domain.payable import Payable, PayableState
from helix.logging import (
    CORRELATION_HEADER,
    configure_logging,
    log_event,
    request_id_var,
    valid_correlation_id,
)

logger = logging.getLogger("helix.api")

PREFIX = "/api/v1"
PROBLEM_JSON = "application/problem+json"
# Multipart framing (boundaries, part headers, the `kind` field) on top of the file itself.
MULTIPART_OVERHEAD = 64 * 1024
MAX_UPLOAD_BODY = MAX_BYTES + MULTIPART_OVERHEAD
UPLOAD_PATH = f"{PREFIX}/documents"


class Problem(BaseModel):
    """RFC 9457 Problem Details."""

    type: str
    title: str
    status: int
    detail: str | None = None
    instance: str | None = None
    code: str | None = None


class FindingOut(BaseModel):
    code: str
    severity: str
    reason: str


class DocumentOut(BaseModel):
    id: str
    kind: DocumentKind
    format: str
    state: DocumentState
    content_hash: str
    original_name: str
    size_bytes: int
    received_at: datetime
    attempts: int
    findings: list[FindingOut]
    extracted_fields: dict[str, Any] | None = Field(
        default=None,
        description="Latest extraction, read-only; null when nothing was extracted. Money is a "
        "string; `issued_at` has no time when the document prints none (DANFE).",
    )


class UploadOut(BaseModel):
    document_id: str
    content_hash: str
    resent: bool


class PayableOut(BaseModel):
    id: str
    nfe_id: str
    supplier_cnpj: str
    order_id: str
    installment_number: str
    due_date: str
    amount: Decimal
    state: PayableState
    boleto_id: str | None


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1)


class CorrectionIn(BaseModel):
    """Fields that override the latest extraction (ADR-0015); the result must still parse."""

    fields: dict[str, Any] = Field(min_length=1)


_PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": Problem, "content": {PROBLEM_JSON: {}}}
    for status in (400, 401, 404, 409, 413, 415, 422, 500)
}


def _problem(
    status: int, code: str, title: str, detail: str | None, instance: str | None
) -> JSONResponse:
    body = Problem(
        type=f"urn:helix:problem:{code}",
        title=title,
        status=status,
        detail=detail,
        instance=instance,
        code=code,
    )
    return JSONResponse(
        body.model_dump(exclude_none=True), status_code=status, media_type=PROBLEM_JSON
    )


class _BodyTooLargeError(Exception):
    pass


class UploadSizeLimit:
    """T2: cut the upload body while it is being received, before it is buffered whole."""

    def __init__(self, app: ASGIApp, limit: int = MAX_UPLOAD_BODY) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != UPLOAD_PATH or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        too_large = _problem(
            413,
            "payload-too-large",
            "Arquivo grande demais",
            f"Máximo de {MAX_BYTES} bytes.",
            UPLOAD_PATH,
        )
        for name, value in scope["headers"]:
            if name == b"content-length" and value.isdigit() and int(value) > self.limit:
                await too_large(scope, receive, send)
                return
        received = 0
        exceeded = False
        started = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    exceeded = True
                    raise _BodyTooLargeError
            return message

        async def guarded_send(message: Message) -> None:
            # The form parser may turn the cut into its own 400: answer 413 instead.
            nonlocal started
            if exceeded:
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except _BodyTooLargeError:
            if started:
                raise
        if exceeded and not started:
            await too_large(scope, receive, send)


class CorrelationId:
    """Accept a valid `X-Correlation-ID` or mint one; bind it to the logs and echo it back."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = next(
            (
                v.decode("latin-1")
                for k, v in scope["headers"]
                if k == CORRELATION_HEADER.lower().encode()
            ),
            None,
        )
        request_id = (
            incoming
            if incoming is not None and valid_correlation_id(incoming)
            else str(uuid.uuid4())
        )
        token = request_id_var.set(request_id)
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message.setdefault("headers", []).append(
                    (CORRELATION_HEADER.lower().encode(), request_id.encode())
                )
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            log_event(
                logger,
                "http_request",
                request_id,
                method=scope["method"],
                path=scope["path"],
                status=status,
            )
            request_id_var.reset(token)


def _now() -> datetime:
    return datetime.now(UTC)


def _document_out(row: DocumentRow, fields: dict[str, Any] | None) -> DocumentOut:
    return DocumentOut(
        id=row.id,
        kind=DocumentKind(row.kind),
        format=row.format,
        state=DocumentState(row.state),
        content_hash=row.content_hash,
        original_name=row.original_name,
        size_bytes=row.size_bytes,
        received_at=row.received_at,
        attempts=row.attempts,
        findings=[FindingOut(**f) for f in row.findings],
        extracted_fields=fields,
    )


def _payable_out(p: Payable) -> PayableOut:
    return PayableOut(
        id=p.id,
        nfe_id=p.nfe_id,
        supplier_cnpj=p.supplier_cnpj,
        order_id=p.order_id,
        installment_number=p.installment.number,
        due_date=p.installment.due_date.isoformat(),
        amount=p.amount,
        state=p.state,
        boleto_id=p.boleto_id,
    )


class _UnknownUserError(Exception):
    pass


class _NotFoundError(Exception):
    def __init__(self, what: str) -> None:
        self.what = what


def _idempotent(
    engine: Engine,
    user: User,
    key: str | None,
    scope: str,
    run: Callable[[], BaseModel],
) -> JSONResponse:
    """Replay the user's stored response for a known key; reuse on another action is refused."""
    if key is not None:
        stored = find_response(engine, user.id, key)
        if stored is not None:
            if stored.scope != scope:
                return _problem(
                    422,
                    "idempotency-key-reused",
                    "Idempotency-Key já usada em outra ação",
                    None,
                    scope,
                )
            return JSONResponse(stored.body, status_code=stored.status)
    body = run().model_dump(mode="json")
    if key is None:
        return JSONResponse(body)
    stored = save_response(engine, user.id, key, scope, 200, body, _now())
    return JSONResponse(stored.body, status_code=stored.status)


UserId = Annotated[str, Header(alias="X-Helix-User", min_length=1, max_length=64)]


def _current_user(user_id: UserId) -> User:
    """T9: the role is looked up in the user registry; the client only says who it is."""
    user = find_user(user_id)
    if user is None:
        raise _UnknownUserError
    return user


CurrentUser = Annotated[User, Depends(_current_user)]
IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
]


def create_app(
    engine: Engine,
    storage_dir: Path,
    limit_provider: Callable[[], Decimal] = approval_limit,
) -> FastAPI:
    app = FastAPI(
        title="Helix API",
        version="1.0.0",
        debug=False,
        responses=_PROBLEM_RESPONSES,
    )
    app.add_middleware(UploadSizeLimit)
    app.add_middleware(CorrelationId)
    configure_logging()

    def openapi_with_correlation_header() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = get_openapi(
                title=app.title, version=app.version, routes=app.routes, summary=app.summary
            )
            header = {
                "description": "Correlation id: the valid one received, or a generated UUID.",
                "schema": {"type": "string"},
            }
            for operations in schema["paths"].values():
                for operation in operations.values():
                    for response in operation["responses"].values():
                        response.setdefault("headers", {})[CORRELATION_HEADER] = header
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi_with_correlation_header  # type: ignore[method-assign]  # FastAPI's documented customization hook

    def handler(
        status: int, code: str, title: str
    ) -> Callable[[Request, Exception], Awaitable[Response]]:
        async def handle(request: Request, exc: Exception) -> Response:
            return _problem(status, code, title, str(exc) or None, request.url.path)

        return handle

    @app.exception_handler(IngestionRejectedError)
    async def _ingestion(request: Request, exc: IngestionRejectedError) -> Response:
        return _problem(exc.status, exc.code, exc.title, exc.detail, request.url.path)

    @app.exception_handler(_UnknownUserError)
    async def _unknown_user(request: Request, exc: _UnknownUserError) -> Response:
        return _problem(
            401, "unknown-user", "Usuário desconhecido", "X-Helix-User", request.url.path
        )

    @app.exception_handler(_NotFoundError)
    async def _not_found(request: Request, exc: _NotFoundError) -> Response:
        return _problem(404, "not-found", "Recurso não encontrado", exc.what, request.url.path)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> Response:
        fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in exc.errors())
        return _problem(
            422, "invalid-request", "Requisição inválida", f"Campos: {fields}", request.url.path
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> Response:
        return _problem(exc.status_code, "http-error", str(exc.detail), None, request.url.path)

    app.add_exception_handler(
        IllegalTransitionError, handler(409, "illegal-transition", "Transição de estado inválida")
    )
    app.add_exception_handler(
        StalePayableError, handler(409, "stale-state", "Estado mudou durante a ação")
    )
    app.add_exception_handler(
        StaleDocumentError, handler(409, "stale-state", "Estado mudou durante a ação")
    )
    app.add_exception_handler(
        InvariantViolationError, handler(422, "invariant-violation", "Regra de negócio violada")
    )

    async def _internal(request: Request, exc: Exception) -> Response:
        # T14: never echo the exception or its traceback to the client.
        return _problem(500, "internal-error", "Erro interno", None, request.url.path)

    app.add_exception_handler(Exception, _internal)

    @app.post(
        UPLOAD_PATH,
        status_code=201,
        responses={200: {"model": UploadOut, "description": "Reenvio: documento original"}},
    )
    async def upload_document(
        file: Annotated[UploadFile, File()],
        kind: Annotated[DocumentKind, Form()],
        response: Response,
    ) -> UploadOut:
        """Receive a supplier file; resending the same content returns the original (I1)."""
        content = await file.read()
        with Session(engine) as session, session.begin():
            result = ingest_upload(
                session,
                storage_dir,
                content,
                file.filename or "",
                kind,
                _now(),
            )
        if result.resent:
            response.status_code = 200
        response.headers["Location"] = f"{UPLOAD_PATH}/{result.document_id}"
        return UploadOut(
            document_id=result.document_id, content_hash=result.content_hash, resent=result.resent
        )

    @app.get(f"{PREFIX}/documents/{{document_id}}")
    def get_document(document_id: str) -> DocumentOut:
        row = load_document_row(engine, document_id)
        if row is None:
            raise _NotFoundError(f"document {document_id}")
        return _document_out(row, latest_fields(engine, [row.id]).get(row.id))

    @app.get(f"{PREFIX}/exceptions")
    def list_exceptions() -> list[DocumentOut]:
        """Exception queue: documents a human must correct or reject."""
        rows = list_document_rows(engine, DocumentState.EXCEPTION)
        fields = latest_fields(engine, [r.id for r in rows])
        return [_document_out(r, fields.get(r.id)) for r in rows]

    @app.post(f"{PREFIX}/documents/{{document_id}}/reject", response_model=DocumentOut)
    def reject(
        document_id: str,
        body: ReasonIn,
        user: CurrentUser,
        idempotency_key: IdempotencyKey = None,
    ) -> JSONResponse:
        def run() -> DocumentOut:
            try:
                reject_document(engine, document_id, user, body.reason, _now())
            except LookupError as exc:
                raise _NotFoundError(f"document {document_id}") from exc
            row = load_document_row(engine, document_id)
            if row is None:
                raise _NotFoundError(f"document {document_id}")
            return _document_out(row, latest_fields(engine, [row.id]).get(row.id))

        return _idempotent(engine, user, idempotency_key, f"reject:{document_id}", run)

    @app.post(f"{PREFIX}/documents/{{document_id}}/correct", response_model=DocumentOut)
    def correct(
        document_id: str,
        body: CorrectionIn,
        user: CurrentUser,
        idempotency_key: IdempotencyKey = None,
    ) -> JSONResponse:
        """Correct a document in exception; it goes back to the rules (EXTRACTED)."""

        def run() -> DocumentOut:
            try:
                correct_document(engine, document_id, user, body.fields, _now())
            except LookupError as exc:
                raise _NotFoundError(f"document {document_id}") from exc
            row = load_document_row(engine, document_id)
            if row is None:
                raise _NotFoundError(f"document {document_id}")
            return _document_out(row, latest_fields(engine, [row.id]).get(row.id))

        return _idempotent(engine, user, idempotency_key, f"correct:{document_id}", run)

    @app.get(f"{PREFIX}/payables")
    def schedule(state: PayableState | None = None) -> list[PayableOut]:
        """Payables schedule ordered by due date."""
        return [_payable_out(p) for p in list_payables(engine, state)]

    @app.get(f"{PREFIX}/payables/{{payable_id}}")
    def get_payable(payable_id: str) -> PayableOut:
        p = load_payable(engine, payable_id)
        if p is None:
            raise _NotFoundError(f"payable {payable_id}")
        return _payable_out(p)

    @app.post(f"{PREFIX}/payables/{{payable_id}}/approve", response_model=PayableOut)
    def approve(
        payable_id: str,
        user: CurrentUser,
        idempotency_key: IdempotencyKey = None,
    ) -> JSONResponse:
        def run() -> PayableOut:
            try:
                p = approve_payable(engine, payable_id, user, limit_provider(), _now())
            except LookupError as exc:
                raise _NotFoundError(f"payable {payable_id}") from exc
            return _payable_out(p)

        return _idempotent(engine, user, idempotency_key, f"approve:{payable_id}", run)

    @app.post(f"{PREFIX}/payables/{{payable_id}}/refuse", response_model=PayableOut)
    def refuse(
        payable_id: str,
        body: ReasonIn,
        user: CurrentUser,
        idempotency_key: IdempotencyKey = None,
    ) -> JSONResponse:
        def run() -> PayableOut:
            try:
                p = refuse_payable(engine, payable_id, user, body.reason, _now())
            except LookupError as exc:
                raise _NotFoundError(f"payable {payable_id}") from exc
            return _payable_out(p)

        return _idempotent(engine, user, idempotency_key, f"refuse:{payable_id}", run)

    @app.get(f"{PREFIX}/exports/payables.csv", response_class=Response)
    def export_csv() -> Response:
        """Approved and already exported payables as CSV; formula cells are neutralized (T12)."""
        rows = [
            p
            for p in list_payables(engine)
            if p.state in (PayableState.APPROVED, PayableState.EXPORTED)
        ]
        return Response(
            payables_to_csv(rows),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="payables.csv"'},
        )

    @app.post(f"{PREFIX}/erp-sim/payables/{{payable_id}}", response_model=PayableOut)
    def erp_receive(
        payable_id: str,
        user: CurrentUser,
        idempotency_key: IdempotencyKey = None,
    ) -> JSONResponse:
        """Simulated ERP intake: an approved payable becomes exported; a retry is replayed (T11)."""

        def run() -> PayableOut:
            try:
                p = export_payable(engine, payable_id, _now())
            except LookupError as exc:
                raise _NotFoundError(f"payable {payable_id}") from exc
            return _payable_out(p)

        return _idempotent(engine, user, idempotency_key, f"erp-send:{payable_id}", run)

    @app.get(f"{PREFIX}/erp-sim/payables")
    def erp_received() -> list[PayableOut]:
        """What the simulated ERP holds: each payable at most once."""
        return [_payable_out(p) for p in list_payables(engine, PayableState.EXPORTED)]

    return app
