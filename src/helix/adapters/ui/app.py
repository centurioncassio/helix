"""Streamlit entrypoint: `streamlit run src/helix/adapters/ui/app.py` (env HELIX_API_URL)."""

import os
import re
from typing import Any

import httpx
import streamlit as st

from helix.adapters.api.reasons import business_reason
from helix.adapters.ui.client import ApiError, HelixApi

USERS = {"Ana Analista": "u-analyst-1", "Bruno Analista": "u-analyst-2", "Gil Gestor": "u-manager"}
INVOICE_LABELS = {
    "access_key": "Chave de acesso",
    "issuer_cnpj": "CNPJ do emitente",
    "recipient_cnpj": "CNPJ do destinatário",
    "number": "Número",
    "series": "Série",
    "issued_at": "Emissão (AAAA-MM-DD)",
    "order_reference": "Pedido",
    "items_total": "Soma dos itens (R$)",
    "total": "Total da nota (R$)",
}
BOLETO_LABELS = {
    "digitable_line": "Linha digitável",
    "beneficiary_cnpj": "CNPJ do beneficiário",
    "order_id": "Pedido",
    "installment_number": "Parcela (ex.: 001)",
    "due_date": "Vencimento (AAAA-MM-DD)",
    "amount": "Valor (R$)",
}
FIELD_HELP = {
    "items_total": "Produtos + frete + seguro + outras despesas + IPI + ICMS ST - desconto.",
    "total": "Use ponto nos centavos, sem separador de milhar: 1234.56",
    "amount": "Use ponto nos centavos, sem separador de milhar: 1234.56",
    "installment_number": "O que vem depois da barra no número do documento: 6/001 é 001.",
}
INSTALLMENT_LABELS = {
    "number": "Duplicata",
    "due_date": "Vencimento (AAAA-MM-DD)",
    "amount": "Valor (R$)",
}
PAYABLE_STATES = {
    "awaiting_boleto": "Aguardando boleto",
    "ready": "Pronto",
    "awaiting_approval": "Aguardando aprovação",
    "approved": "Aprovado",
    "refused": "Recusado",
    "exported": "Exportado",
}
DOCUMENT_KINDS = {"NF-e (XML ou DANFE em PDF)": "nfe", "Boleto (PDF)": "boleto"}
UPLOAD_LIMIT_ENV = "HELIX_UI_MAX_UPLOADS_PER_SESSION"
DEFAULT_UPLOAD_LIMIT = 5
MAX_UPLOAD_MB = 10  # the API enforces the same limit (T2); here the file is not even received


# Measured in the demo image (0.1 CPU, 512 MB) with 3 simultaneous visits and the worker busy: the
# slowest API answer took 0.5 s. httpx's default (5 s) turns a loaded moment into a false "API
# failure"; 30 s is ~60x the measured worst and still ends well before a stuck request matters.
API_TIMEOUT_SECONDS = 30.0


def _api(user_id: str) -> HelixApi:
    http = st.session_state.get("http")
    if http is None:
        http = httpx.Client(
            base_url=os.environ.get("HELIX_API_URL", "http://localhost:8000"),
            timeout=API_TIMEOUT_SECONDS,
        )
    return HelixApi(http, user_id)


def _plain(text: str) -> str:
    """Text from the document, the file name or the API, shown as text and never as Markdown."""
    return re.sub(r"[^\w\s]|_", lambda m: chr(92) + m.group(0), text)


def _guard(action: object, hint: str = "") -> None:
    try:
        action()  # type: ignore[operator]
    except ApiError as exc:
        st.error(_plain(str(exc)) + hint)
    else:
        st.rerun()


def _installment_inputs(key: str, known: list[dict[str, Any]]) -> list[dict[str, str]]:
    count = st.number_input(
        "Quantidade de duplicatas", min_value=1, value=len(known) or 1, step=1, key=f"count-{key}"
    )
    installments = []
    for n in range(int(count)):
        row = known[n] if n < len(known) else {}
        cells = zip(st.columns(3), INSTALLMENT_LABELS.items(), strict=True)
        installments.append(
            {
                name: cell.text_input(label, value=row.get(name, ""), key=f"dup-{n}-{name}-{key}")
                for cell, (name, label) in cells
            }
        )
    return installments


def _fields_form(api: HelixApi, doc: dict[str, Any]) -> None:
    """Every field of a PDF: prefilled with the latest extraction, or blank when there is none.

    Confirming sends the installments of a DANFE, even unchanged. The values come from the
    document (untrusted): they only go into input widgets, which show plain text, never into
    Markdown or HTML.
    """
    key, read, is_nfe = doc["id"], doc["extracted_fields"], doc["kind"] == "nfe"
    if read is None:
        st.caption(
            "Nenhum campo foi aproveitado da leitura. Preencha todos, conferindo no documento."
        )
    labels = INVOICE_LABELS if is_nfe else BOLETO_LABELS
    before = {name: (read or {}).get(name) or "" for name in labels}
    columns = st.columns(3)
    typed = {
        name: columns[i % 3].text_input(
            label, value=before[name], key=f"field-{name}-{key}", help=FIELD_HELP.get(name)
        )
        for i, (name, label) in enumerate(labels.items())
    }
    blank = [labels[name] for name, value in typed.items() if not value.strip()]
    patch: dict[str, Any] = {n: v for n, v in typed.items() if read is None or v != before[n]}
    if is_nfe:
        patch["installments"] = _installment_inputs(key, (read or {}).get("installments") or [])
        blank += [
            f"{INSTALLMENT_LABELS[name]} da linha {n}"
            for n, row in enumerate(patch["installments"], start=1)
            for name, value in row.items()
            if not value.strip()
        ]
    action = "Enviar campos preenchidos" if read is None else "Confirmar campos conferidos"
    if st.button(action, key=f"confirm-{key}", type="primary"):
        hint = _plain(f" Campos em branco: {', '.join(blank)}.") if blank else ""
        _guard(lambda: api.correct(key, patch), hint)


def _exceptions_page(api: HelixApi) -> None:
    st.header("Fila de exceções")
    docs = api.exceptions()
    if not docs:
        st.info("Nenhuma exceção pendente.")
    for doc in docs:
        with st.container(border=True):
            st.subheader(_plain(f"{doc['original_name']} ({doc['kind']})"))
            for f in doc["findings"]:
                st.markdown(f"- {business_reason(f['code'])}")
                st.text(f"Detalhe: {f['reason']}")  # may quote the document: never as Markdown
            key = doc["id"]
            if doc["format"] != "xml":
                # A queue of open forms tripled the page time in the demo image (0.1 CPU): only a
                # DANFE waiting for confirmation starts open.
                to_confirm = doc["kind"] == "nfe" and doc["extracted_fields"] is not None
                if to_confirm or st.toggle("Preencher ou corrigir campos", key=f"open-{key}"):
                    _fields_form(api, doc)
            else:
                name = st.text_input("Campo a corrigir", key=f"name-{key}")
                value = st.text_input("Novo valor", key=f"value-{key}")
                if st.button("Corrigir", key=f"correct-{key}"):
                    _guard(lambda d=doc, n=name, v=value: api.correct(d["id"], {n: v}))
            why = st.text_input("Motivo da rejeição", key=f"why-{key}")
            if st.button("Rejeitar", key=f"reject-{key}"):
                _guard(lambda d=doc, w=why: api.reject(d["id"], w))


def _upload_limit() -> int:
    raw = os.environ.get(UPLOAD_LIMIT_ENV, "").strip() or str(DEFAULT_UPLOAD_LIMIT)
    if not raw.isdecimal():
        raise ValueError(f"{UPLOAD_LIMIT_ENV} must be a non-negative integer")
    return int(raw)


def _upload_page(api: HelixApi) -> None:
    """T13: every file sent counts, even a refused one, because it costs the same to check."""
    st.header("Enviar documento")
    limit = _upload_limit()
    sent = st.session_state.get("uploads_sent", 0)
    if sent < limit:
        kind = st.selectbox("Tipo", list(DOCUMENT_KINDS))
        file = st.file_uploader("Arquivo", type=["xml", "pdf"], max_upload_size=MAX_UPLOAD_MB)
        if st.button("Enviar", disabled=file is None) and file is not None:
            sent += 1
            st.session_state["uploads_sent"] = sent
            try:
                result = api.upload(file.name, file.getvalue(), DOCUMENT_KINDS[kind])
            except ApiError as exc:
                st.error(_plain(str(exc)))
            else:
                if result["resent"]:
                    st.info("Este arquivo já tinha sido recebido; nada foi duplicado.")
                else:
                    st.success("Documento recebido. O resultado aparece na fila ou na agenda.")
    if sent >= limit:
        st.warning(
            f"Limite de {limit} envios por sessão atingido. As outras páginas seguem ativas."
        )
    else:
        st.caption(f"Envios restantes nesta sessão: {limit - sent} de {limit}.")


def _approvals_page(api: HelixApi) -> None:
    st.header("Aprovações")
    pending = api.payables("awaiting_approval")
    if not pending:
        st.info("Nenhum título aguardando aprovação.")
    for p in pending:
        with st.container(border=True):
            st.markdown(f"**{p['supplier_cnpj']}** · pedido {p['order_id']} · R$ {p['amount']}")
            st.caption(f"Vencimento {p['due_date']} · duplicata {p['installment_number']}")
            if st.button("Aprovar", key=f"approve-{p['id']}"):
                _guard(lambda p=p: api.approve(p["id"]))
            why = st.text_input("Motivo da recusa", key=f"refuse-why-{p['id']}")
            if st.button("Recusar", key=f"refuse-{p['id']}"):
                _guard(lambda p=p, w=why: api.refuse(p["id"], w))


def _schedule_page(api: HelixApi) -> None:
    st.header("Agenda de pagamentos")
    rows = api.payables()
    st.table(
        [
            {
                "Vencimento": p["due_date"],
                "Fornecedor (CNPJ)": p["supplier_cnpj"],
                "Pedido": p["order_id"],
                "Duplicata": p["installment_number"],
                "Valor (R$)": p["amount"],
                "Situação": PAYABLE_STATES.get(p["state"], p["state"]),
            }
            for p in rows
        ]
    )


def main() -> None:
    st.set_page_config(page_title="Helix", layout="wide")
    user = st.sidebar.selectbox("Usuário", list(USERS))
    pages = {
        "Fila de exceções": _exceptions_page,
        "Aprovações": _approvals_page,
        "Agenda de pagamentos": _schedule_page,
        "Enviar documento": _upload_page,
    }
    page = st.sidebar.radio("Página", list(pages))
    api = _api(USERS[user])
    try:
        pages[page](api)
    except (ApiError, httpx.HTTPError) as exc:
        st.error(f"Falha ao consultar a API: {_plain(str(exc))}")


main()
