from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.comum import DataHora, Hora, HorarioAula, Modelo, PessoaResumo, SalaRef, Semestre, texto_opcional


class Reserva(Modelo):
    id: int
    sala: SalaRef
    professor: PessoaResumo
    data: date
    inicio: Hora
    fim: Hora
    horario_inicio_id: int
    horario_fim_id: int
    quantidade_aulas: int
    status: str
    observacao: str | None
    grupo_recorrencia_id: int | None
    criado_em: DataHora
    criado_por: PessoaResumo
    decidida_em: DataHora | None
    decidida_por: PessoaResumo | None
    motivo_recusa: str | None
    cancelada_em: DataHora | None
    cancelada_por: PessoaResumo | None
    motivo_cancelamento: str | None
    pode_cancelar: bool
    pode_decidir: bool


class Conflito(BaseModel):
    data: date
    inicio: Hora
    fim: Hora
    reserva_id: int
    sala_id: int
    professor: PessoaResumo
    status: str


class ReservaEntrada(BaseModel):
    sala_id: int
    data: date
    horario_ids: list[int]
    observacao: texto_opcional(200) = None
    professor_id: int | None = None


class PreviaEntrada(BaseModel):
    sala_id: int
    data_inicio: date
    horario_ids: list[int]
    professor_id: int | None = None


class RecorrenteEntrada(PreviaEntrada):
    datas: list[date]
    observacao: texto_opcional(200) = None


class OcorrenciaPrevia(BaseModel):
    data: date
    livre: bool
    conflitos: list[Conflito]


class PreviaSaida(BaseModel):
    sala: SalaRef
    semestre: Semestre
    dia_semana: int
    inicio: Hora
    fim: Hora
    horario_ids: list[int]
    ocorrencias: list[OcorrenciaPrevia]
    total: int
    livres: int
    em_conflito: int


class GrupoRecorrencia(BaseModel):
    id: int
    sala: SalaRef
    professor: PessoaResumo
    semestre: Semestre
    dia_semana: int
    inicio: Hora
    fim: Hora
    criado_em: DataHora
    total_ocorrencias: int
    ocorrencias_ativas: int
    ocorrencias_pendentes: int
    ocorrencias_aprovadas: int


class GrupoComReservas(BaseModel):
    grupo: GrupoRecorrencia
    reservas: list[Reserva]


class CancelarEntrada(BaseModel):
    motivo: texto_opcional(200) = None


class CancelarGrupoSaida(BaseModel):
    grupo_recorrencia_id: int
    canceladas: int
    reservas_ids: list[int]


class ReservaNaAula(BaseModel):
    id: int
    professor: PessoaResumo
    inicio: Hora
    fim: Hora
    status: str


class AulaDisponibilidade(BaseModel):
    horario: HorarioAula
    livre: bool
    passou: bool
    reserva: ReservaNaAula | None


class Disponibilidade(BaseModel):
    sala_id: int
    data: date
    dia_semana: int
    aulas: list[AulaDisponibilidade]


# ---------------------------------------------------------------- aprovação (§4.11, contrato 1.5)
class RecusarEntrada(BaseModel):
    motivo: texto_opcional(200) = None


class AprovarGrupoEntrada(BaseModel):
    recusar_ids: list[int] | None = None
    motivo: texto_opcional(200) = None


class DecisaoGrupo(BaseModel):
    grupo: GrupoRecorrencia
    reservas: list[Reserva]
    aprovadas_ids: list[int]
    recusadas_ids: list[int]


class Solicitacao(BaseModel):
    tipo: Literal["avulsa", "recorrente"]
    reserva_id: int | None
    grupo_recorrencia_id: int | None
    sala: SalaRef
    professor: PessoaResumo
    criado_por: PessoaResumo
    criado_em: DataHora
    dia_semana: int
    inicio: Hora
    fim: Hora
    observacao: str | None
    primeira_data: date
    ultima_data: date
    pendentes: int
    expira_em: DataHora
    reservas: list[Reserva]


class ContagemSolicitacoes(BaseModel):
    solicitacoes: int
    reservas: int
    proxima_expiracao: DataHora | None
