"""Streamlit entrypoint: `streamlit run src/helix/adapters/ui/app.py` (env HELIX_API_URL)."""

import os

import httpx
import streamlit as st

from helix.adapters.ui.client import ApiError, HelixApi
from helix.adapters.ui.reasons import business_reason

USERS = {"Ana Analista": "u-analyst-1", "Bruno Analista": "u-analyst-2", "Gil Gestor": "u-manager"}
PAYABLE_STATES = {
    "awaiting_boleto": "Aguardando boleto",
    "ready": "Pronto",
    "awaiting_approval": "Aguardando aprovação",
    "approved": "Aprovado",
    "refused": "Recusado",
    "exported": "Exportado",
}


def _api(user_id: str) -> HelixApi:
    http = st.session_state.get("http")
    if http is None:
        http = httpx.Client(base_url=os.environ.get("HELIX_API_URL", "http://localhost:8000"))
    return HelixApi(http, user_id)


def _guard(action: object) -> None:
    try:
        action()  # type: ignore[operator]
    except ApiError as exc:
        st.error(str(exc))
    else:
        st.rerun()


def _exceptions_page(api: HelixApi) -> None:
    st.header("Fila de exceções")
    docs = api.exceptions()
    if not docs:
        st.info("Nenhuma exceção pendente.")
    for doc in docs:
        with st.container(border=True):
            st.subheader(f"{doc['original_name']} ({doc['kind']})")
            for f in doc["findings"]:
                st.markdown(f"- {business_reason(f['code'])}")
                st.caption(f"Detalhe: {f['reason']}")
            key = doc["id"]
            name = st.text_input("Campo a corrigir", key=f"name-{key}")
            value = st.text_input("Novo valor", key=f"value-{key}")
            if st.button("Corrigir", key=f"correct-{key}"):
                _guard(lambda d=doc, n=name, v=value: api.correct(d["id"], {n: v}))
            why = st.text_input("Motivo da rejeição", key=f"why-{key}")
            if st.button("Rejeitar", key=f"reject-{key}"):
                _guard(lambda d=doc, w=why: api.reject(d["id"], w))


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
    page = st.sidebar.radio("Página", ["Fila de exceções", "Aprovações", "Agenda de pagamentos"])
    api = _api(USERS[user])
    try:
        {
            "Fila de exceções": _exceptions_page,
            "Aprovações": _approvals_page,
            "Agenda de pagamentos": _schedule_page,
        }[page](api)
    except (ApiError, httpx.HTTPError) as exc:
        st.error(f"Falha ao consultar a API: {exc}")


main()
