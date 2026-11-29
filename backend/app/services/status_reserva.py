"""Status efetivo da reserva (ADR-0011, contrato 1.5 §2.4): a **única** definição da regra.

Uma linha gravada `pendente` cujo início (`data + inicio`) já chegou **é** `expirada`, mesmo antes de o banco ser
atualizado (não há worker; o Render dorme). Toda resposta e todo filtro usam o status efetivo; o banco só recebe
`expirada` quando a linha atrapalha uma escrita (`expirar_vencidas`, chamada por quem já trancou a linha).

Regra para o resto do backend: **nenhum outro módulo compara `Reserva.status == "pendente"` cru** (nem em Python,
nem em SQL). Use `status_efetivo`/`ocupa_horario` para objetos e `status_efetivo_sql`/`filtro_status`/
`ocupa_horario_sql` para consultas. O único lugar fora daqui que olha o status gravado é a busca das linhas que a
restrição de exclusão enxerga (`status IN STATUS_OCUPAM`), porque é exatamente o predicado do banco.

"Agora" é `app.core.tempo.agora()` (hora local sem fuso), comparado com `data + inicio` sem fuso, como em
`DATA_PASSADA` e `RESERVA_JA_INICIADA`. Quem monta uma resposta usa **um** `agora` para a lista inteira.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import DateTime, and_, case, literal, or_, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.core.tempo import momento
from app.models import STATUS_OCUPAM, STATUS_RESERVA, Reserva

PENDENTE, APROVADA, RECUSADA, EXPIRADA, CANCELADA = STATUS_RESERVA

# Valores aceitos no filtro `status=` (§4.10): os cinco status, `todas` e o sinônimo obsoleto `ativa`.
TODAS = "todas"
ATIVA_OBSOLETO = "ativa"
FILTROS_STATUS = (*STATUS_RESERVA, TODAS, ATIVA_OBSOLETO)
PADRAO_AGENDA = STATUS_OCUPAM  # o que ocupa o horário
PADRAO_MINHAS = (PENDENTE, APROVADA, RECUSADA, EXPIRADA)  # tudo menos cancelada


# ---------------------------------------------------------------- Python (objetos já carregados)
def vencida(r: Reserva, agora: datetime) -> bool:
    """`True` se a aula já começou (`agora >= data + inicio`)."""
    return agora >= momento(r.data, r.inicio)


def status_efetivo(r: Reserva, agora: datetime) -> str:
    if r.status == PENDENTE and vencida(r, agora):
        return EXPIRADA
    return r.status


def ocupa_horario(r: Reserva, agora: datetime) -> bool:
    return status_efetivo(r, agora) in STATUS_OCUPAM


# ---------------------------------------------------------------- SQL
def _inicio_sql() -> ColumnElement:
    return Reserva.data + Reserva.inicio  # date + time = timestamp sem fuso


def _agora_sql(agora: datetime) -> ColumnElement:
    return literal(agora, DateTime())


def _pendente_valida(agora: datetime) -> ColumnElement[bool]:
    # Usa o índice parcial ix_reservas_pendentes (data, inicio) WHERE status = 'pendente'.
    return and_(Reserva.status == PENDENTE, _inicio_sql() > _agora_sql(agora))


def _pendente_vencida(agora: datetime) -> ColumnElement[bool]:
    return and_(Reserva.status == PENDENTE, _inicio_sql() <= _agora_sql(agora))


def status_efetivo_sql(agora: datetime) -> ColumnElement[str]:
    """`CASE WHEN status = 'pendente' AND data + inicio <= :agora THEN 'expirada' ELSE status END`."""
    return case((_pendente_vencida(agora), EXPIRADA), else_=Reserva.status)


def ocupa_horario_sql(agora: datetime) -> ColumnElement[bool]:
    """`status = 'aprovada' OR (status = 'pendente' AND data + inicio > :agora)`."""
    return or_(Reserva.status == APROVADA, _pendente_valida(agora))


def ainda_nao_comecou_sql(agora: datetime) -> ColumnElement[bool]:
    return _inicio_sql() > _agora_sql(agora)


def filtro_status(valores: Iterable[str], agora: datetime) -> ColumnElement[bool]:
    """Condição para uma lista de status **efetivos** (§4.10). `todas` vale por tudo; `ativa` = pendente + aprovada."""
    pedidos: set[str] = set()
    for v in valores:
        if v == TODAS:
            return true()
        if v == ATIVA_OBSOLETO:
            pedidos.update(STATUS_OCUPAM)
        elif v in STATUS_RESERVA:
            pedidos.add(v)
        else:  # o router já valida; aqui é defesa
            raise ValueError(f"status desconhecido: {v!r}")
    condicoes: list[ColumnElement[bool]] = []
    for v in sorted(pedidos):
        if v == PENDENTE:
            condicoes.append(_pendente_valida(agora))
        elif v == EXPIRADA:
            condicoes.append(or_(Reserva.status == EXPIRADA, _pendente_vencida(agora)))
        else:
            condicoes.append(Reserva.status == v)
    return or_(*condicoes)


# ---------------------------------------------------------------- persistência preguiçosa
def expirar_vencidas(db: Session, linhas: Sequence[Reserva], agora: datetime) -> list[Reserva]:
    """Grava `expirada` nas linhas `pendente` vencidas, que o chamador **já trancou** (`FOR UPDATE`). Sem commit.

    Devolve as que mudaram. As outras ficam como estão.
    """
    mudaram = [r for r in linhas if r.status == PENDENTE and vencida(r, agora)]
    for r in mudaram:
        r.status = EXPIRADA
    if mudaram:
        db.flush()
    return mudaram
