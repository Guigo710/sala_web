from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Query, status

from app.core.seguranca import Admin, Db, UsuarioAtual, UsuarioOpcional
from app.core.tempo import agora
from app.schemas import reservas as sr
from app.services import aprovacao, apresentacao, recorrencia
from app.services import reservas as servico
from app.services.status_reserva import FILTROS_STATUS

router = APIRouter(prefix="/reservas", tags=["reservas"])

# Status efetivo (contrato 1.5 §2.4, §4.10): os cinco status, `todas` e o sinônimo obsoleto `ativa`.
StatusFiltro = Literal[FILTROS_STATUS]  # type: ignore[valid-type]


@router.get("", response_model=list[sr.Reserva], summary="Agenda (período obrigatório)")
def agenda(
    db: Db,
    usuario: UsuarioOpcional,
    mes: str | None = None,
    data: date | None = None,
    de: date | None = None,
    ate: date | None = None,
    sala_id: Annotated[list[int] | None, Query()] = None,
    professor_id: int | None = None,
    status_: Annotated[list[StatusFiltro] | None, Query(alias="status")] = None,
) -> list[sr.Reserva]:
    ref = agora()
    lista = servico.agenda(db, mes, data, de, ate, sala_id, professor_id, status_, ref)
    return apresentacao.reservas(lista, usuario, ref)


@router.get("/minhas", response_model=list[sr.Reserva], summary="Minhas reservas")
def minhas(
    db: Db,
    usuario: UsuarioAtual,
    periodo: Literal["futuras", "passadas", "todas"] = "futuras",
    status_: Annotated[list[StatusFiltro] | None, Query(alias="status")] = None,
) -> list[sr.Reserva]:
    ref = agora()
    return apresentacao.reservas(servico.listar_minhas(db, usuario, periodo, status_, ref), usuario, ref)


# Fila do admin: declarada antes de /{reserva_id} (contrato §4.11).
@router.get("/solicitacoes", response_model=list[sr.Solicitacao], summary="Fila de aprovação (admin)")
def solicitacoes(
    db: Db,
    admin: Admin,
    sala_id: Annotated[list[int] | None, Query()] = None,
    professor_id: int | None = None,
    tipo: Literal["avulsa", "recorrente"] | None = None,
    de: date | None = None,
    ate: date | None = None,
    ordem: Literal["urgencia", "chegada"] = "urgencia",
) -> list[sr.Solicitacao]:
    ref = agora()
    itens = aprovacao.fila(db, ref, sala_id, professor_id, tipo, de, ate, ordem)
    return apresentacao.solicitacoes(itens, admin, ref)


@router.get(
    "/solicitacoes/contagem", response_model=sr.ContagemSolicitacoes, summary="Contador de solicitações (admin)"
)
def contagem_solicitacoes(db: Db, admin: Admin) -> sr.ContagemSolicitacoes:
    c = aprovacao.contagem(db, agora())
    return sr.ContagemSolicitacoes(
        solicitacoes=c.solicitacoes, reservas=c.reservas, proxima_expiracao=c.proxima_expiracao
    )


@router.post("", response_model=sr.Reserva, status_code=status.HTTP_201_CREATED, summary="Reserva avulsa")
def criar(entrada: sr.ReservaEntrada, db: Db, usuario: UsuarioAtual) -> sr.Reserva:
    reserva = servico.criar_avulsa(
        db, usuario, entrada.sala_id, entrada.data, entrada.horario_ids, entrada.observacao, entrada.professor_id
    )
    return apresentacao.reserva(reserva, usuario)


@router.post("/recorrentes/previa", response_model=sr.PreviaSaida, summary="Prévia da recorrência (não grava)")
def previa(entrada: sr.PreviaEntrada, db: Db, usuario: UsuarioAtual) -> sr.PreviaSaida:
    return recorrencia.previa(db, usuario, entrada)


@router.post(
    "/recorrentes",
    response_model=sr.GrupoComReservas,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar reserva recorrente",
)
def confirmar(entrada: sr.RecorrenteEntrada, db: Db, usuario: UsuarioAtual) -> sr.GrupoComReservas:
    grupo, reservas = recorrencia.confirmar(db, usuario, entrada)
    return apresentacao.grupo_com_reservas(grupo, reservas, usuario)


@router.get("/grupos/{grupo_id}", response_model=sr.GrupoComReservas)
def obter_grupo(grupo_id: int, db: Db, usuario: UsuarioAtual) -> sr.GrupoComReservas:
    grupo, reservas = servico.grupo_com_reservas(db, grupo_id, usuario)
    return apresentacao.grupo_com_reservas(grupo, reservas, usuario)


@router.post("/grupos/{grupo_id}/cancelar", response_model=sr.CancelarGrupoSaida)
def cancelar_grupo(
    grupo_id: int,
    db: Db,
    usuario: UsuarioAtual,
    entrada: Annotated[sr.CancelarEntrada | None, Body()] = None,
) -> sr.CancelarGrupoSaida:
    ids = servico.cancelar_grupo(db, grupo_id, usuario, entrada.motivo if entrada else None)
    return sr.CancelarGrupoSaida(grupo_recorrencia_id=grupo_id, canceladas=len(ids), reservas_ids=ids)


@router.post("/grupos/{grupo_id}/aprovar", response_model=sr.DecisaoGrupo, summary="Aprovar série (admin)")
def aprovar_grupo(
    grupo_id: int,
    db: Db,
    admin: Admin,
    entrada: Annotated[sr.AprovarGrupoEntrada | None, Body()] = None,
) -> sr.DecisaoGrupo:
    entrada = entrada or sr.AprovarGrupoEntrada()
    d = aprovacao.aprovar_grupo(db, grupo_id, admin, entrada.recusar_ids, entrada.motivo)
    return apresentacao.decisao_grupo(d.grupo, d.reservas, admin, d.aprovadas_ids, d.recusadas_ids)


@router.post("/grupos/{grupo_id}/recusar", response_model=sr.DecisaoGrupo, summary="Recusar série (admin)")
def recusar_grupo(
    grupo_id: int,
    db: Db,
    admin: Admin,
    entrada: Annotated[sr.RecusarEntrada | None, Body()] = None,
) -> sr.DecisaoGrupo:
    d = aprovacao.recusar_grupo(db, grupo_id, admin, entrada.motivo if entrada else None)
    return apresentacao.decisao_grupo(d.grupo, d.reservas, admin, d.aprovadas_ids, d.recusadas_ids)


@router.get("/{reserva_id}", response_model=sr.Reserva)
def obter(reserva_id: int, db: Db, usuario: UsuarioOpcional) -> sr.Reserva:
    return apresentacao.reserva(servico.obter(db, reserva_id), usuario)


@router.post("/{reserva_id}/cancelar", response_model=sr.Reserva)
def cancelar(
    reserva_id: int,
    db: Db,
    usuario: UsuarioAtual,
    entrada: Annotated[sr.CancelarEntrada | None, Body()] = None,
) -> sr.Reserva:
    reserva = servico.cancelar(db, reserva_id, usuario, entrada.motivo if entrada else None)
    return apresentacao.reserva(reserva, usuario)


@router.post("/{reserva_id}/aprovar", response_model=sr.Reserva, summary="Aprovar solicitação (admin)")
def aprovar(reserva_id: int, db: Db, admin: Admin) -> sr.Reserva:
    return apresentacao.reserva(aprovacao.aprovar(db, reserva_id, admin), admin)


@router.post("/{reserva_id}/recusar", response_model=sr.Reserva, summary="Recusar solicitação (admin)")
def recusar(
    reserva_id: int,
    db: Db,
    admin: Admin,
    entrada: Annotated[sr.RecusarEntrada | None, Body()] = None,
) -> sr.Reserva:
    reserva = aprovacao.recusar(db, reserva_id, admin, entrada.motivo if entrada else None)
    return apresentacao.reserva(reserva, admin)
