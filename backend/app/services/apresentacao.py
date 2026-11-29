"""Converte models em objetos JSON do contrato (§3)."""

from datetime import datetime

from app.core.tempo import agora, fuso, momento
from app.models import FotoSala, GrupoRecorrencia, Professor, Reserva, Sala
from app.schemas import reservas as sr
from app.schemas import salas as ss
from app.schemas.comum import PessoaResumo, SalaRef
from app.schemas.comum import Semestre as SemestreSaida
from app.schemas.softwares import Software as SoftwareSaida
from app.services.status_reserva import APROVADA, PENDENTE, ocupa_horario, status_efetivo, vencida


def pessoa(p: Professor | None) -> PessoaResumo | None:
    return PessoaResumo(id=p.id, nome=p.nome) if p is not None else None


def sala_ref(s: Sala) -> SalaRef:
    return SalaRef(id=s.id, nome=s.nome, tipo=s.tipo)


def fotos_ordenadas(sala: Sala) -> list[FotoSala]:
    return sorted(sala.fotos, key=lambda f: (f.ordem, f.id))


def foto(f: FotoSala) -> ss.Foto:
    return ss.Foto.model_validate(f)


def _equipamentos(sala: Sala) -> list[ss.SalaEquipamento]:
    itens = sorted(sala.equipamentos, key=lambda se: (se.equipamento.nome.lower(), se.equipamento_id))
    return [
        ss.SalaEquipamento(
            equipamento_id=se.equipamento_id,
            nome=se.equipamento.nome,
            quantidade=se.quantidade,
            especificacao=se.especificacao,
        )
        for se in itens
    ]


def _campos_resumo(sala: Sala) -> dict:
    fotos = fotos_ordenadas(sala)
    return {
        "id": sala.id,
        "nome": sala.nome,
        "tipo": sala.tipo,
        "tipo_rotulo": sala.tipo_rotulo,
        "capacidade": sala.capacidade,
        "localizacao": sala.localizacao,
        "ativo": sala.ativo,
        "foto_capa_url": fotos[0].url if fotos else None,
        "equipamentos": _equipamentos(sala),
    }


def sala_resumo(sala: Sala) -> ss.SalaResumo:
    return ss.SalaResumo(**_campos_resumo(sala))


def sala_detalhe(sala: Sala) -> ss.SalaDetalhe:
    softwares = sorted(sala.softwares, key=lambda s: (s.nome.lower(), s.versao or "", s.id))
    return ss.SalaDetalhe(
        **_campos_resumo(sala),
        descricao=sala.descricao,
        fotos=[foto(f) for f in fotos_ordenadas(sala)],
        softwares=[SoftwareSaida.model_validate(s) for s in softwares],
        criado_em=sala.criado_em,
        atualizado_em=sala.atualizado_em,
    )


def ve_motivo_recusa(r: Reserva, usuario: Professor | None) -> bool:
    """`motivo_recusa` só para o dono da reserva e para admin (§3.11)."""
    return usuario is not None and (usuario.eh_admin or r.professor_id == usuario.id)


def pode_cancelar(r: Reserva, usuario: Professor | None, referencia: datetime | None = None) -> bool:
    """§3.11: pendente ou aprovada (efetivo); professor só a própria e antes do início; admin sempre."""
    ref = referencia or agora()
    if usuario is None or not ocupa_horario(r, ref):
        return False
    if usuario.eh_admin:
        return True
    return r.professor_id == usuario.id and not vencida(r, ref)


def pode_decidir(r: Reserva, usuario: Professor | None, referencia: datetime | None = None) -> bool:
    """§3.11: admin e status efetivo pendente."""
    return usuario is not None and usuario.eh_admin and status_efetivo(r, referencia or agora()) == PENDENTE


def reserva(r: Reserva, usuario: Professor | None, referencia: datetime | None = None) -> sr.Reserva:
    ref = referencia or agora()
    return sr.Reserva(
        id=r.id,
        sala=sala_ref(r.sala),
        professor=pessoa(r.professor),
        data=r.data,
        inicio=r.inicio,
        fim=r.fim,
        horario_inicio_id=r.horario_inicio_id,
        horario_fim_id=r.horario_fim_id,
        quantidade_aulas=r.quantidade_aulas,
        status=status_efetivo(r, ref),
        observacao=r.observacao,
        grupo_recorrencia_id=r.grupo_recorrencia_id,
        criado_em=r.criado_em,
        criado_por=pessoa(r.criado_por),
        decidida_em=r.decidida_em,
        decidida_por=pessoa(r.decidida_por),
        motivo_recusa=r.motivo_recusa if ve_motivo_recusa(r, usuario) else None,
        cancelada_em=r.cancelada_em,
        cancelada_por=pessoa(r.cancelada_por),
        motivo_cancelamento=r.motivo_cancelamento,
        pode_cancelar=pode_cancelar(r, usuario, ref),
        pode_decidir=pode_decidir(r, usuario, ref),
    )


def reservas(
    lista: list[Reserva], usuario: Professor | None, referencia: datetime | None = None
) -> list[sr.Reserva]:
    """Um único "agora" para a lista inteira: status, `pode_cancelar` e `pode_decidir` coerentes entre si."""
    ref = referencia or agora()
    return [reserva(r, usuario, ref) for r in lista]


def conflito(r: Reserva, referencia: datetime | None = None) -> sr.Conflito:
    return sr.Conflito(
        data=r.data,
        inicio=r.inicio,
        fim=r.fim,
        reserva_id=r.id,
        sala_id=r.sala_id,
        professor=pessoa(r.professor),
        status=status_efetivo(r, referencia or agora()),
    )


def grupo(g: GrupoRecorrencia, ocorrencias: list[Reserva], referencia: datetime | None = None) -> sr.GrupoRecorrencia:
    """`ocorrencias`: todas as reservas do grupo, em qualquer status (`reservas.reservas_do_grupo`)."""
    ref = referencia or agora()
    efetivos = [status_efetivo(r, ref) for r in ocorrencias]
    pendentes, aprovadas = efetivos.count(PENDENTE), efetivos.count(APROVADA)
    return sr.GrupoRecorrencia(
        id=g.id,
        sala=sala_ref(g.sala),
        professor=pessoa(g.professor),
        semestre=SemestreSaida.model_validate(g.semestre),
        dia_semana=g.dia_semana,
        inicio=g.inicio,
        fim=g.fim,
        criado_em=g.criado_em,
        total_ocorrencias=len(ocorrencias),
        ocorrencias_ativas=pendentes + aprovadas,
        ocorrencias_pendentes=pendentes,
        ocorrencias_aprovadas=aprovadas,
    )


def grupo_com_reservas(
    g: GrupoRecorrencia, ocorrencias: list[Reserva], usuario: Professor | None, referencia: datetime | None = None
) -> sr.GrupoComReservas:
    ref = referencia or agora()
    return sr.GrupoComReservas(grupo=grupo(g, ocorrencias, ref), reservas=reservas(ocorrencias, usuario, ref))


def decisao_grupo(
    g: GrupoRecorrencia,
    ocorrencias: list[Reserva],
    usuario: Professor,
    aprovadas_ids: list[int],
    recusadas_ids: list[int],
) -> sr.DecisaoGrupo:
    ref = agora()
    return sr.DecisaoGrupo(
        grupo=grupo(g, ocorrencias, ref),
        reservas=reservas(ocorrencias, usuario, ref),
        aprovadas_ids=aprovadas_ids,
        recusadas_ids=recusadas_ids,
    )


def solicitacoes(itens: list[list[Reserva]], usuario: Professor, referencia: datetime) -> list[sr.Solicitacao]:
    """Cada item: as ocorrências pendentes (efetivo) de uma avulsa (1) ou de uma série, já por data (§3.14)."""
    return [solicitacao(ocorrencias, usuario, referencia) for ocorrencias in itens]


def solicitacao(ocorrencias: list[Reserva], usuario: Professor, referencia: datetime) -> sr.Solicitacao:
    primeira, ultima = ocorrencias[0], ocorrencias[-1]
    recorrente = primeira.grupo_recorrencia_id is not None
    return sr.Solicitacao(
        tipo="recorrente" if recorrente else "avulsa",
        reserva_id=None if recorrente else primeira.id,
        grupo_recorrencia_id=primeira.grupo_recorrencia_id,
        sala=sala_ref(primeira.sala),
        professor=pessoa(primeira.professor),
        criado_por=pessoa(primeira.criado_por),
        criado_em=min(r.criado_em for r in ocorrencias),
        dia_semana=primeira.data.isoweekday(),
        inicio=primeira.inicio,
        fim=primeira.fim,
        observacao=primeira.observacao,
        primeira_data=primeira.data,
        ultima_data=ultima.data,
        pendentes=len(ocorrencias),
        expira_em=expira_em(primeira),
        reservas=reservas(ocorrencias, usuario, referencia),
    )


def expira_em(r: Reserva) -> datetime:
    """Início da ocorrência (`data + inicio`), no fuso `TZ` (a hora sem fuso é a hora local)."""
    return momento(r.data, r.inicio).replace(tzinfo=fuso())
