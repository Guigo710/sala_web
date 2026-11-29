"""Decisões do admin sobre solicitações e a fila de aprovação (RN10, RN11, ADR-0011, contrato 1.5 §4.11).

Travas (ADR-0011, "Concorrência"): **aprovar** reescreve linhas que a restrição de exclusão enxerga, então pega a
trava da sala (`travar_sala`) antes de trancar as linhas por `id`; recusar e expirar só tiram linhas do predicado e
trancam apenas as linhas, também por `id`. Mesma ordem da criação: trava da sala → linhas por `id`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.erros import (
    ErroApi,
    erro_validacao,
    reserva_ja_cancelada,
    solicitacao_ja_aprovada,
    solicitacao_recusada,
)
from app.core.tempo import agora, agora_tz, momento
from app.models import GrupoRecorrencia, Professor, Reserva
from app.services.comum import obter_ou_404
from app.services.reservas import expirar_e_falhar, obter, reservas_do_grupo, trancar, travar_sala
from app.services.status_reserva import (
    APROVADA,
    CANCELADA,
    EXPIRADA,
    PENDENTE,
    RECUSADA,
    expirar_vencidas,
    filtro_status,
    status_efetivo,
)


def _sala_inativa() -> ErroApi:
    return ErroApi(
        422, "SALA_INATIVA", "Este ambiente foi desativado; a solicitação não pode ser aprovada. Recuse-a."
    )


def _professor_inativo() -> ErroApi:
    return ErroApi(
        422, "PROFESSOR_INATIVO", "A conta deste professor está desativada; a solicitação não pode ser aprovada."
    )


def _exigir_pendente(db: Session, reserva: Reserva, ref: datetime) -> None:
    """Tabela de status do §4.11 (aprovar e recusar)."""
    efetivo = status_efetivo(reserva, ref)
    if efetivo == EXPIRADA:
        expirar_e_falhar(db, reserva, ref)
    if efetivo == APROVADA:
        raise solicitacao_ja_aprovada()
    if efetivo == RECUSADA:
        raise solicitacao_recusada()
    if efetivo == CANCELADA:
        raise reserva_ja_cancelada()


def _conferir_ativos(reserva: Reserva) -> None:
    if not reserva.sala.ativo:
        raise _sala_inativa()
    if not reserva.professor.ativo:
        raise _professor_inativo()


def _marcar_aprovada(r: Reserva, admin: Professor, quando: datetime) -> None:
    r.status = APROVADA
    r.decidida_em = quando
    r.decidida_por_id = admin.id


def _marcar_recusada(r: Reserva, admin: Professor, quando: datetime, motivo: str | None) -> None:
    r.status = RECUSADA
    r.decidida_em = quando
    r.decidida_por_id = admin.id
    r.motivo_recusa = motivo


# ---------------------------------------------------------------- avulsa ou ocorrência
def aprovar(db: Session, reserva_id: int, admin: Professor) -> Reserva:
    sala_id = obter(db, reserva_id).sala_id  # 404; a sala de uma reserva nunca muda
    travar_sala(db, sala_id)
    reserva = trancar(db, reserva_id)
    _exigir_pendente(db, reserva, agora())
    _conferir_ativos(reserva)
    _marcar_aprovada(reserva, admin, agora_tz())
    db.commit()
    db.refresh(reserva)
    return reserva


def recusar(db: Session, reserva_id: int, admin: Professor, motivo: str | None) -> Reserva:
    reserva = trancar(db, reserva_id)
    _exigir_pendente(db, reserva, agora())
    _marcar_recusada(reserva, admin, agora_tz(), motivo)
    db.commit()
    db.refresh(reserva)
    return reserva


# ---------------------------------------------------------------- série
@dataclass
class Decisao:
    grupo: GrupoRecorrencia
    reservas: list[Reserva]
    aprovadas_ids: list[int]
    recusadas_ids: list[int]


def _trancar_grupo(db: Session, grupo_id: int) -> list[Reserva]:
    """Todas as ocorrências do grupo, trancadas em ordem de `id`."""
    return list(
        db.scalars(
            select(Reserva)
            .where(Reserva.grupo_recorrencia_id == grupo_id)
            .order_by(Reserva.id)
            .with_for_update(of=Reserva)
            .execution_options(populate_existing=True)
        ).unique()
    )


def _resultado(db: Session, grupo: GrupoRecorrencia, aprovadas: list[int], recusadas: list[int]) -> Decisao:
    db.commit()
    db.refresh(grupo)
    return Decisao(grupo, reservas_do_grupo(db, grupo.id, recarregar=True), aprovadas, recusadas)


def _por_data(linhas: Sequence[Reserva]) -> list[Reserva]:
    return sorted(linhas, key=lambda r: (r.data, r.inicio, r.id))


def aprovar_grupo(
    db: Session, grupo_id: int, admin: Professor, recusar_ids: Sequence[int] | None, motivo: str | None
) -> Decisao:
    """Aprova as pendentes do grupo, menos as de `recusar_ids`, que são recusadas. Uma transação (§4.11)."""
    pedidos = list(recusar_ids or [])
    recusar = set(pedidos)
    if len(recusar) != len(pedidos):
        raise erro_validacao("body.recusar_ids", "ids repetidos")
    grupo = obter_ou_404(db, GrupoRecorrencia, grupo_id, "Grupo de recorrência não encontrado.")

    travar_sala(db, grupo.sala_id)
    linhas = _trancar_grupo(db, grupo.id)
    if recusar - {r.id for r in linhas}:
        raise ErroApi(
            422, "RESERVA_FORA_DO_GRUPO", "Alguma das datas a recusar não pertence a esta reserva recorrente."
        )

    ref = agora()
    expirar_vencidas(db, linhas, ref)
    pendentes = [r for r in _por_data(linhas) if status_efetivo(r, ref) == PENDENTE]
    a_recusar = [r for r in pendentes if r.id in recusar]
    a_aprovar = [r for r in pendentes if r.id not in recusar]
    if a_aprovar:
        _conferir_ativos(a_aprovar[0])  # mesma sala e mesmo professor em todas; erro → rollback, nada gravado

    quando = agora_tz()
    for r in a_aprovar:
        _marcar_aprovada(r, admin, quando)
    for r in a_recusar:
        _marcar_recusada(r, admin, quando, motivo)
    return _resultado(db, grupo, [r.id for r in a_aprovar], [r.id for r in a_recusar])


def recusar_grupo(db: Session, grupo_id: int, admin: Professor, motivo: str | None) -> Decisao:
    """Recusa todas as pendentes do grupo (mesmo motivo); sem trava de sala nem conferência de ativos."""
    grupo = obter_ou_404(db, GrupoRecorrencia, grupo_id, "Grupo de recorrência não encontrado.")
    linhas = _trancar_grupo(db, grupo.id)
    ref = agora()
    expirar_vencidas(db, linhas, ref)
    pendentes = [r for r in _por_data(linhas) if status_efetivo(r, ref) == PENDENTE]
    quando = agora_tz()
    for r in pendentes:
        _marcar_recusada(r, admin, quando, motivo)
    return _resultado(db, grupo, [], [r.id for r in pendentes])


# ---------------------------------------------------------------- fila e contador (só leitura)
def _intervalo_invalido() -> ErroApi:
    return ErroApi(422, "INTERVALO_INVALIDO", "A data final deve ser igual ou posterior à inicial.")


def _chave_item(r: Reserva) -> tuple[str, int]:
    return ("g", r.grupo_recorrencia_id) if r.grupo_recorrencia_id is not None else ("r", r.id)


def fila(
    db: Session,
    ref: datetime,
    sala_ids: Sequence[int] | None = None,
    professor_id: int | None = None,
    tipo: str | None = None,
    de: date | None = None,
    ate: date | None = None,
    ordem: str = "urgencia",
) -> list[list[Reserva]]:
    """Itens da fila (§4.11): cada um é a lista, por data, das ocorrências pendentes (efetivo) de uma avulsa ou série.

    Uma consulta só (sala, professor e criado_por vêm por join); o agrupamento é em Python. Nada é gravado.
    """
    if de is not None and ate is not None and ate < de:
        raise _intervalo_invalido()
    stmt = select(Reserva).where(filtro_status([PENDENTE], ref))
    if sala_ids:
        stmt = stmt.where(Reserva.sala_id.in_(list(sala_ids)))
    if professor_id is not None:
        stmt = stmt.where(Reserva.professor_id == professor_id)
    if tipo == "avulsa":
        stmt = stmt.where(Reserva.grupo_recorrencia_id.is_(None))
    elif tipo == "recorrente":
        stmt = stmt.where(Reserva.grupo_recorrencia_id.is_not(None))
    stmt = stmt.order_by(Reserva.data, Reserva.inicio, Reserva.id)

    itens: dict[tuple[str, int], list[Reserva]] = {}
    for r in db.scalars(stmt).unique():
        itens.setdefault(_chave_item(r), []).append(r)

    def no_periodo(ocorrencias: list[Reserva]) -> bool:
        return any((de is None or r.data >= de) and (ate is None or r.data <= ate) for r in ocorrencias)

    selecionados = [(chave, oc) for chave, oc in itens.items() if no_periodo(oc)]

    def expira(oc: list[Reserva]) -> datetime:
        return momento(oc[0].data, oc[0].inicio)

    def criado(oc: list[Reserva]) -> datetime:
        return min(r.criado_em for r in oc)

    if ordem == "chegada":
        selecionados.sort(key=lambda item: (criado(item[1]), expira(item[1]), item[0]))
    else:
        selecionados.sort(key=lambda item: (expira(item[1]), criado(item[1]), item[0]))
    return [oc for _, oc in selecionados]


@dataclass
class Contagem:
    solicitacoes: int
    reservas: int
    proxima_expiracao: datetime | None  # hora local sem fuso


def contagem(db: Session, ref: datetime) -> Contagem:
    """Contador do menu: uma consulta agregada sobre o índice parcial das pendentes (sem montar os itens)."""
    series = func.count(func.distinct(Reserva.grupo_recorrencia_id))
    avulsas = func.count().filter(Reserva.grupo_recorrencia_id.is_(None))
    linha = db.execute(
        select(series + avulsas, func.count(), func.min(Reserva.data + Reserva.inicio)).where(
            filtro_status([PENDENTE], ref)
        )
    ).one()
    return Contagem(solicitacoes=linha[0], reservas=linha[1], proxima_expiracao=linha[2])
