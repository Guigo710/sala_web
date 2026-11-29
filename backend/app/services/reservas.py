"""Reservas: criação avulsa, conflitos (service + constraint), consultas e cancelamento (RN03–RN08, RN10, RN11)."""

import calendar
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import NoReturn

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager

from app.core.erros import (
    ErroApi,
    nao_encontrado,
    nome_constraint,
    reserva_ja_cancelada,
    sem_permissao,
    solicitacao_expirada,
    solicitacao_recusada,
    sqlstate,
)
from app.core.tempo import agora, agora_tz, momento
from app.models import STATUS_OCUPAM, GrupoRecorrencia, HorarioAula, Professor, Reserva, Sala
from app.services import apresentacao
from app.services.status_reserva import (
    APROVADA,
    CANCELADA,
    EXPIRADA,
    PADRAO_AGENDA,
    PADRAO_MINHAS,
    PENDENTE,
    RECUSADA,
    ainda_nao_comecou_sql,
    expirar_vencidas,
    filtro_status,
    ocupa_horario,
    ocupa_horario_sql,
    status_efetivo,
    vencida,
)
from app.services.aulas import validar_bloco
from app.services.comum import obter_ou_404

CONSTRAINT_CONFLITO = "ex_reservas_sem_sobreposicao"

# Classe do advisory lock de criação de reservas (1º argumento de pg_advisory_xact_lock(int, int)); o 2º é a sala.
CLASSE_TRAVA_SALA = 0x5A1A


def travar_sala(db: Session, sala_id: int) -> None:
    """Uma criação ou aprovação de reserva por vez em cada sala, até o fim da transação (commit ou rollback).

    Ordem fixa em todo o backend (ADR-0011): esta trava primeiro, depois as linhas por `id` (`FOR UPDATE`).
    Recusar, cancelar e expirar não pegam a trava (só tiram linhas do predicado da restrição).

    Sem isto, INSERTs simultâneos que se sobrepõem podem dar *deadlock* na restrição de exclusão: cada um grava a
    entrada no índice GiST e depois espera a transação do outro ao conferir (SQLSTATE 40P01, que não é
    IntegrityError e virava 500 ERRO_INTERNO; visto uma vez no teste de concorrência, ticket 68). Com a trava, a
    checagem `buscar_conflitos` feita em seguida já enxerga a reserva de quem terminou antes e responde 409; a
    restrição de exclusão continua como garantia final (ADR-0003). Reservas de salas diferentes não se esperam.
    """
    db.execute(select(func.pg_advisory_xact_lock(CLASSE_TRAVA_SALA, sala_id)))


@dataclass
class Bloco:
    """Dados validados comuns à reserva avulsa e à recorrente."""

    sala: Sala
    aulas: list[HorarioAula]
    inicio: time
    fim: time
    dono: Professor


def preparar_bloco(
    db: Session,
    usuario: Professor,
    sala_id: int,
    data: date,
    horario_ids: Sequence[int],
    professor_id: int | None,
) -> Bloco:
    """Regras comuns de criação (contrato §4.10)."""
    if professor_id is not None and not usuario.eh_admin:
        raise sem_permissao("Só o administrador pode reservar em nome de outro professor.")

    sala = db.get(Sala, sala_id)
    if sala is None:
        raise nao_encontrado("Ambiente não encontrado.")
    if not sala.ativo:
        raise ErroApi(422, "SALA_INATIVA", "Este ambiente está desativado e não aceita reservas.")

    aulas, inicio, fim = validar_bloco(db, horario_ids, data)

    if momento(data, inicio) <= agora():
        raise ErroApi(422, "DATA_PASSADA", "Não é possível reservar um horário que já começou ou passou.")

    dono = usuario
    if professor_id is not None:
        encontrado = db.get(Professor, professor_id)
        if encontrado is None:
            raise nao_encontrado("Professor não encontrado.")
        if not encontrado.ativo:
            raise ErroApi(422, "PROFESSOR_INATIVO", "A conta deste professor está desativada.")
        dono = encontrado

    return Bloco(sala=sala, aulas=aulas, inicio=inicio, fim=fim, dono=dono)


def _sobrepoe(sala_id: int, datas: Sequence[date], inicio: time, fim: time) -> list:
    """Mesma sala, alguma das datas e intervalo sobreposto a [inicio, fim) (encostar não conflita)."""
    return [
        Reserva.sala_id == sala_id,
        Reserva.data.in_(list(datas)),
        Reserva.inicio < fim,
        Reserva.fim > inicio,
    ]


def _por_data(reservas: Sequence[Reserva]) -> list[Reserva]:
    return sorted(reservas, key=lambda r: (r.data, r.inicio, r.id))


def buscar_conflitos(
    db: Session, sala_id: int, datas: Sequence[date], inicio: time, fim: time, ref: datetime | None = None
) -> list[Reserva]:
    """Reservas da sala que sobrepõem o bloco e **ocupam o horário** pelo status efetivo (só leitura; prévia)."""
    if not datas:
        return []
    ref = ref or agora()
    stmt = select(Reserva).where(*_sobrepoe(sala_id, datas, inicio, fim), ocupa_horario_sql(ref))
    return _por_data(list(db.scalars(stmt).unique()))


def liberar_vencidas_e_buscar_conflitos(
    db: Session, sala_id: int, datas: Sequence[date], inicio: time, fim: time, ref: datetime
) -> list[Reserva]:
    """Expiração preguiçosa na criação (ADR-0011): chamar **depois** de `travar_sala`.

    Tranca, em ordem de `id`, as linhas que a restrição de exclusão enxerga sobrepondo o pedido
    (`status IN ('pendente','aprovada')`, o predicado do banco, não o status efetivo); as pendentes vencidas viram
    `expirada` nesta transação (senão o INSERT daria 23P01) e as demais são o conflito.
    """
    if not datas:
        return []
    linhas = list(
        db.scalars(
            select(Reserva)
            .where(*_sobrepoe(sala_id, datas, inicio, fim), Reserva.status.in_(STATUS_OCUPAM))
            .order_by(Reserva.id)
            .with_for_update(of=Reserva)
            .execution_options(populate_existing=True)
        ).unique()
    )
    expirar_vencidas(db, linhas, ref)
    return _por_data([r for r in linhas if ocupa_horario(r, ref)])


def erro_conflito(conflitos: Sequence[Reserva], ref: datetime | None = None) -> ErroApi:
    ref = ref or agora()
    return ErroApi(
        409,
        "CONFLITO_RESERVA",
        "Sala não disponível neste horário.",
        conflitos=[apresentacao.conflito(r, ref).model_dump(mode="json") for r in conflitos],
    )


def eh_violacao_conflito(erro: IntegrityError) -> bool:
    return nome_constraint(erro) == CONSTRAINT_CONFLITO or sqlstate(erro) == "23P01"


def nova_reserva(bloco: Bloco, data: date, usuario: Professor, observacao: str | None) -> Reserva:
    """Status inicial (§2.4): professor → pendente (solicitação); admin → aprovada, decidida por ele.

    `decidida_em` usa o `now()` do banco, o mesmo instante de `criado_em` (início da transação).
    """
    reserva = Reserva(
        sala_id=bloco.sala.id,
        professor_id=bloco.dono.id,
        data=data,
        inicio=bloco.inicio,
        fim=bloco.fim,
        horario_inicio_id=bloco.aulas[0].id,
        horario_fim_id=bloco.aulas[-1].id,
        quantidade_aulas=len(bloco.aulas),
        status=PENDENTE,
        observacao=observacao,
        criado_por_id=usuario.id,
    )
    if usuario.eh_admin:
        reserva.status = APROVADA
        reserva.decidida_em = func.now()
        reserva.decidida_por_id = usuario.id
    return reserva


def criar_avulsa(
    db: Session,
    usuario: Professor,
    sala_id: int,
    data: date,
    horario_ids: Sequence[int],
    observacao: str | None,
    professor_id: int | None,
) -> Reserva:
    bloco = preparar_bloco(db, usuario, sala_id, data, horario_ids, professor_id)

    travar_sala(db, bloco.sala.id)
    ref = agora()
    conflitos = liberar_vencidas_e_buscar_conflitos(db, bloco.sala.id, [data], bloco.inicio, bloco.fim, ref)
    if conflitos:
        raise erro_conflito(conflitos, ref)

    reserva = nova_reserva(bloco, data, usuario, observacao)
    db.add(reserva)
    try:
        db.commit()
    except IntegrityError as e:
        # Garantia final: outra escrita (fora da trava, ex.: direto no banco) ocupou o horário (ADR-0003).
        db.rollback()
        if eh_violacao_conflito(e):
            raise erro_conflito(buscar_conflitos(db, sala_id, [data], bloco.inicio, bloco.fim)) from None
        raise
    db.refresh(reserva)
    return reserva


# ---------------------------------------------------------------- consultas
MAX_DIAS_INTERVALO = 62


def _intervalo_invalido(detail: str) -> ErroApi:
    return ErroApi(422, "INTERVALO_INVALIDO", detail)


def resolver_intervalo(mes: str | None, data: date | None, de: date | None, ate: date | None) -> tuple[date, date]:
    """Exatamente um modo: mes | data | de+ate (≤ 62 dias, inclusivos)."""
    modos = sum([mes is not None, data is not None, de is not None or ate is not None])
    if modos != 1:
        raise _intervalo_invalido("Informe exatamente um período: mes, data ou de + ate.")
    if mes is not None:
        m = re.fullmatch(r"(\d{4})-(\d{2})", mes)
        if not m or not 1 <= int(m.group(2)) <= 12:
            raise _intervalo_invalido("Mês inválido; use AAAA-MM.")
        ano, num = int(m.group(1)), int(m.group(2))
        return date(ano, num, 1), date(ano, num, calendar.monthrange(ano, num)[1])
    if data is not None:
        return data, data
    if de is None or ate is None:
        raise _intervalo_invalido("Informe de e ate juntos.")
    if ate < de:
        raise _intervalo_invalido("A data final deve ser igual ou posterior à inicial.")
    if (ate - de).days + 1 > MAX_DIAS_INTERVALO:
        raise _intervalo_invalido(f"O período pode ter no máximo {MAX_DIAS_INTERVALO} dias.")
    return de, ate


def agenda(
    db: Session,
    mes: str | None,
    data: date | None,
    de: date | None,
    ate: date | None,
    sala_ids: Sequence[int] | None,
    professor_id: int | None,
    status: Sequence[str] | None,
    ref: datetime,
) -> list[Reserva]:
    """`GET /reservas`: resolve o período (§4.10) e lista. `ref`: o mesmo "agora" da resposta."""
    inicio, fim = resolver_intervalo(mes, data, de, ate)
    return listar_agenda(db, inicio, fim, sala_ids, professor_id, status or PADRAO_AGENDA, ref)


def _ordenado_por_sala(stmt):  # noqa: ANN001, ANN202
    return stmt.join(Reserva.sala).options(contains_eager(Reserva.sala))


def listar_agenda(
    db: Session,
    de: date,
    ate: date,
    sala_ids: Sequence[int] | None,
    professor_id: int | None,
    status: Sequence[str],
    ref: datetime,
) -> list[Reserva]:
    stmt = _ordenado_por_sala(select(Reserva)).where(
        Reserva.data >= de, Reserva.data <= ate, filtro_status(status, ref)
    )
    if sala_ids:
        stmt = stmt.where(Reserva.sala_id.in_(list(sala_ids)))
    if professor_id is not None:
        stmt = stmt.where(Reserva.professor_id == professor_id)
    stmt = stmt.order_by(Reserva.data, Reserva.inicio, Sala.nome, Reserva.id)
    return list(db.scalars(stmt).unique())


def listar_minhas(
    db: Session, usuario: Professor, periodo: str, status: Sequence[str] | None, ref: datetime
) -> list[Reserva]:
    hoje, hora = ref.date(), ref.time()
    nao_terminou = or_(Reserva.data > hoje, and_(Reserva.data == hoje, Reserva.fim > hora))

    stmt = select(Reserva).where(Reserva.professor_id == usuario.id, filtro_status(status or PADRAO_MINHAS, ref))
    if periodo == "futuras":
        stmt = stmt.where(nao_terminou).order_by(Reserva.data, Reserva.inicio, Reserva.id)
    else:
        if periodo == "passadas":
            stmt = stmt.where(~nao_terminou)
        stmt = stmt.order_by(Reserva.data.desc(), Reserva.inicio.desc(), Reserva.id.desc())
    return list(db.scalars(stmt).unique())


def obter(db: Session, reserva_id: int) -> Reserva:
    return obter_ou_404(db, Reserva, reserva_id, "Reserva não encontrada.")


def obter_grupo(db: Session, grupo_id: int, usuario: Professor) -> GrupoRecorrencia:
    grupo = obter_ou_404(db, GrupoRecorrencia, grupo_id, "Grupo de recorrência não encontrado.")
    if not usuario.eh_admin and grupo.professor_id != usuario.id:
        raise sem_permissao("Esta reserva recorrente é de outro professor.")
    return grupo


def reservas_do_grupo(db: Session, grupo_id: int, recarregar: bool = False) -> list[Reserva]:
    """Ocorrências do grupo por data, numa consulta só.

    `recarregar=True` sobrescreve os objetos já na sessão (ex.: logo após o commit da criação, quando
    `criado_em` e os relacionamentos ainda não foram carregados).
    """
    stmt = (
        select(Reserva)
        .where(Reserva.grupo_recorrencia_id == grupo_id)
        .order_by(Reserva.data, Reserva.inicio, Reserva.id)
    )
    if recarregar:
        stmt = stmt.execution_options(populate_existing=True)
    return list(db.scalars(stmt).unique())


def grupo_com_reservas(db: Session, grupo_id: int, usuario: Professor) -> tuple[GrupoRecorrencia, list[Reserva]]:
    """Grupo (dono ou admin) e suas ocorrências por data."""
    grupo = obter_grupo(db, grupo_id, usuario)
    return grupo, reservas_do_grupo(db, grupo.id)


# ---------------------------------------------------------------- cancelamento (RN07)
def trancar(db: Session, reserva_id: int) -> Reserva:
    """A linha com `FOR UPDATE` (dados recarregados depois da espera), ou 404."""
    reserva = db.scalars(
        select(Reserva)
        .where(Reserva.id == reserva_id)
        .with_for_update(of=Reserva)
        .execution_options(populate_existing=True)
    ).unique().first()
    if reserva is None:
        raise nao_encontrado("Reserva não encontrada.")
    return reserva


def expirar_e_falhar(db: Session, reserva: Reserva, ref: datetime) -> NoReturn:
    """Pendente vencida numa escrita: grava `expirada`, faz commit e responde `409 SOLICITACAO_EXPIRADA` (§2.4)."""
    if expirar_vencidas(db, [reserva], ref):
        db.commit()
    raise solicitacao_expirada()


def _marcar_cancelada(r: Reserva, usuario: Professor, motivo: str | None) -> None:
    r.status = CANCELADA
    r.cancelada_em = agora_tz()
    r.cancelada_por_id = usuario.id
    r.motivo_cancelamento = motivo


def cancelar(db: Session, reserva_id: int, usuario: Professor, motivo: str | None) -> Reserva:
    """Cancela pendente ou aprovada (§4.10). Só a trava da linha (cancelar tira a linha do predicado)."""
    reserva = trancar(db, reserva_id)
    if not usuario.eh_admin and reserva.professor_id != usuario.id:
        raise sem_permissao("Você só pode cancelar as suas reservas.")
    ref = agora()
    efetivo = status_efetivo(reserva, ref)
    if efetivo == EXPIRADA:
        expirar_e_falhar(db, reserva, ref)
    if efetivo == RECUSADA:
        raise solicitacao_recusada()
    if efetivo == CANCELADA:
        raise reserva_ja_cancelada()
    if efetivo == APROVADA and not usuario.eh_admin and vencida(reserva, ref):
        raise ErroApi(422, "RESERVA_JA_INICIADA", "A aula já começou; não é mais possível cancelar.")

    _marcar_cancelada(reserva, usuario, motivo)
    db.commit()
    db.refresh(reserva)
    return reserva


def cancelar_grupo(db: Session, grupo_id: int, usuario: Professor, motivo: str | None) -> list[int]:
    """Ocorrências pendentes ou aprovadas (efetivo) que ainda não começaram, trancadas por `id`."""
    obter_grupo(db, grupo_id, usuario)
    ref = agora()
    candidatas = list(
        db.scalars(
            select(Reserva)
            .where(
                Reserva.grupo_recorrencia_id == grupo_id,
                ocupa_horario_sql(ref),
                ainda_nao_comecou_sql(ref),
            )
            .order_by(Reserva.id)
            .with_for_update(of=Reserva)
            .execution_options(populate_existing=True)
        ).unique()
    )
    canceladas = _por_data(candidatas)
    for r in canceladas:
        _marcar_cancelada(r, usuario, motivo)
    db.commit()
    return [r.id for r in canceladas]
