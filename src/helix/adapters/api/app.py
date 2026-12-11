"""HTTP API v1 (ADR-0011): the only door to the rules; errors as RFC 9457 Problem Details."""

import logging
import math
import time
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
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from helix.adapters.api.reasons import business_reason
from helix.adapters.api.users import find_user
from helix.adapters.db.documents import (
    StaleDocumentError,
    count_documents,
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
from helix.settings import upload_limit, upload_window_seconds

logger = logging.getLogger("helix.api")

PREFIX = "/api/v1"
PROBLEM_JSON = "application/problem+json"
# Multipart framing (boundaries, part headers, the `kind` field) on top of the file itself.
MULTIPART_OVERHEAD = 64 * 1024
MAX_UPLOAD_BODY = MAX_BYTES + MULTIPART_OVERHEAD
UPLOAD_PATH = f"{PREFIX}/documents"
# Largest JSON body of any other write route (a correction with many installments is a few KB).
MAX_WRITE_BODY = 64 * 1024
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# The API answers data, never a page: nothing it returns may load or run anything (T16).
API_CSP = "default-src 'none'; frame-ancestors 'self'"
SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"SAMEORIGIN"),
    (b"strict-transport-security", b"max-age=31536000"),
)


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
    reason: str = Field(description="Technical detail of the finding, in Portuguese.")
    motive: str = Field(description="What the rule code means for the business, in Portuguese.")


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


class SummaryOut(BaseModel):
    """The dashboard numbers: documents by outcome and the payables still to decide or pay."""

    documents_total: int
    documents_reconciled_direct: int = Field(description="Reconciled without any human correction.")
    documents_corrected: int = Field(description="Corrected by a human at least once.")
    documents_rejected: int
    exceptions_open: int
    payables_awaiting_approval: int
    payables_awaiting_approval_amount: Decimal
    payables_scheduled: int = Field(description="Approved or already exported.")
    payables_scheduled_amount: Decimal


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1)


class CorrectionIn(BaseModel):
    """Fields that override the latest extraction (ADR-0015); the result must still parse."""

    fields: dict[str, Any] = Field(min_length=1)


# Magic bytes -> served type. Anything else is the XML, shown as plain text so it is never parsed.
_FILE_TYPES = {
    b"%PDF-": "application/pdf",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}
_XML_AS_TEXT = "text/plain"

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
    """T2: cut a write body while it is being received, before it is buffered whole.

    The upload gets the file limit; every other write route gets the small JSON limit.
    """

    def __init__(
        self, app: ASGIApp, limit: int = MAX_UPLOAD_BODY, write_limit: int = MAX_WRITE_BODY
    ) -> None:
        self.app = app
        self.limit = limit
        self.write_limit = write_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return
        is_upload = scope["path"] == UPLOAD_PATH and scope["method"] == "POST"
        limit = self.limit if is_upload else self.write_limit
        too_large = _problem(
            413,
            "payload-too-large",
            "Arquivo grande demais" if is_upload else "Requisição grande demais",
            f"Máximo de {MAX_BYTES if is_upload else limit} bytes.",
            scope["path"],
        )
        for name, value in scope["headers"]:
            if name == b"content-length" and value.isdigit() and int(value) > limit:
                await too_large(scope, receive, send)
                return
        if not is_upload:
            # Small by limit: read it whole, so a route that never reads its body is cut too.
            body = bytearray()
            more = True
            while more:
                message = await receive()
                if message["type"] != "http.request":
                    return
                body += message.get("body", b"")
                if len(body) > limit:
                    await too_large(scope, receive, send)
                    return
                more = message.get("more_body", False)
            replayed = False

            async def replay() -> Message:
                nonlocal replayed
                if replayed:
                    return await receive()
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, replay, send)
            return
        received = 0
        exceeded = False
        started = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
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


class UploadRateLimit:
    """T13: one fixed window for the whole server, counting every upload attempt.

    The counter is global on purpose: no header (`X-Helix-User`, `X-Forwarded-For`) or cookie
    picks the bucket, so none can reset it. Cost accepted: a visitor can use up everyone's quota
    until the window turns over.
    """

    def __init__(
        self,
        app: ASGIApp,
        limit: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.limit = limit
        self.window = window_seconds
        self.clock = clock
        self.started = clock()
        self.count = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != UPLOAD_PATH or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        now = self.clock()
        if now - self.started >= self.window:
            self.started, self.count = now, 0
        if self.count >= self.limit:
            retry_after = max(1, math.ceil(self.started + self.window - now))
            refused = _problem(
                429,
                "upload-rate-limited",
                "Limite de envios atingido",
                f"Máximo de {self.limit} envios a cada {self.window} segundos; "
                f"tente de novo em {retry_after} segundos.",
                UPLOAD_PATH,
            )
            refused.headers["Retry-After"] = str(retry_after)
            await refused(scope, receive, send)
            return
        self.count += 1
        await self.app(scope, receive, send)


class SecurityHeaders:
    """T16: headers that keep a browser from interpreting what the API returns."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_api = scope["path"].startswith(f"{PREFIX}/")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                headers.extend(SECURITY_HEADERS)
                if is_api:
                    headers.append((b"content-security-policy", API_CSP.encode()))
            await send(message)

        await self.app(scope, receive, send_with_headers)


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
        findings=[FindingOut(**f, motive=business_reason(f["code"])) for f in row.findings],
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


class SinglePageFiles(StaticFiles):
    """The built web interface: an unknown path opens `index.html` (client-side routes)."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or scope["path"].startswith(f"{PREFIX}/"):
                raise
            return await super().get_response("index.html", scope)


def create_app(
    engine: Engine,
    storage_dir: Path,
    limit_provider: Callable[[], Decimal] = approval_limit,
    clock: Callable[[], float] = time.monotonic,
    web_dir: Path | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Helix API",
        version="1.0.0",
        debug=False,
        responses=_PROBLEM_RESPONSES,
    )
    app.add_middleware(UploadSizeLimit)
    app.add_middleware(
        UploadRateLimit, limit=upload_limit(), window_seconds=upload_window_seconds(), clock=clock
    )
    app.add_middleware(SecurityHeaders)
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
        responses={
            200: {"model": UploadOut, "description": "Reenvio: documento original"},
            429: {"model": Problem, "content": {PROBLEM_JSON: {}}},
        },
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

    @app.get(
        f"{PREFIX}/documents/{{document_id}}/file",
        response_class=Response,
        responses={200: {"content": {m: {} for m in (*_FILE_TYPES.values(), _XML_AS_TEXT)}}},
    )
    def get_document_file(document_id: str) -> Response:
        """The original file, byte for byte, typed by its magic bytes and never as markup (T16)."""
        row = load_document_row(engine, document_id)
        path = None if row is None else storage_dir / row.content_hash
        if row is None or path is None or not path.is_file():
            raise _NotFoundError(f"document {document_id}")
        content = path.read_bytes()
        media_type = next(
            (m for magic, m in _FILE_TYPES.items() if content.startswith(magic)), _XML_AS_TEXT
        )
        return Response(
            content,
            media_type=media_type,
            headers={"Content-Disposition": f'inline; filename="{row.id}"'},
        )

    @app.get(f"{PREFIX}/summary")
    def summary() -> SummaryOut:
        """The dashboard numbers."""
        counts = count_documents(engine)
        payables = list_payables(engine)
        waiting = [p for p in payables if p.state is PayableState.AWAITING_APPROVAL]
        scheduled = [
            p for p in payables if p.state in (PayableState.APPROVED, PayableState.EXPORTED)
        ]
        return SummaryOut(
            documents_total=counts.total,
            documents_reconciled_direct=counts.reconciled_direct,
            documents_corrected=counts.corrected,
            documents_rejected=counts.by_state.get(DocumentState.REJECTED.value, 0),
            exceptions_open=counts.by_state.get(DocumentState.EXCEPTION.value, 0),
            payables_awaiting_approval=len(waiting),
            payables_awaiting_approval_amount=sum((p.amount for p in waiting), Decimal(0)),
            payables_scheduled=len(scheduled),
            payables_scheduled_amount=sum((p.amount for p in scheduled), Decimal(0)),
        )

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

    if web_dir is not None:  # last: the API routes above win over the catch-all mount
        app.mount("/", SinglePageFiles(directory=web_dir, html=True), name="web")

    return app
