"""Ticket 80 (rodada 6, ADR-0011): migration 0004, restrições no banco e o status efetivo num lugar só."""

import os
import re
from datetime import datetime, time, timedelta
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.db import engine
from app.models import Professor, Reserva
from app.services.status_reserva import (
    filtro_status,
    ocupa_horario,
    ocupa_horario_sql,
    status_efetivo,
    status_efetivo_sql,
)
from tests.conftest import PASTA_BACKEND, TERCA_REF

PASTA_APP = Path(__file__).resolve().parents[1] / "app"


def _alembic() -> AlembicConfig:
    cfg = AlembicConfig(os.path.join(PASTA_BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(PASTA_BACKEND, "alembic"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"].replace("%", "%%"))
    return cfg


def _restricoes(conn) -> dict[str, str]:
    return dict(
        conn.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'reservas'::regclass"
            )
        ).all()
    )


# ---------------------------------------------------------------- migration 0004
def test_migration_0004_sobe_e_desce_com_dados(db, sala_id, aulas):
    cfg = _alembic()
    admin_id = db.scalar(select(Professor.id).where(Professor.rm == "admin"))
    h = aulas["manha"][0]
    db.close()
    engine.dispose()
    insert = (
        "INSERT INTO reservas (sala_id, professor_id, data, inicio, fim, horario_inicio_id, horario_fim_id,"
        " quantidade_aulas, status, criado_por_id{extra_cols}) VALUES (:s, :p, :d, :i, :f, :h, :h, 1, :st, :p{extra})"
    )
    try:
        command.downgrade(cfg, "0003")
        with engine.begin() as conn:
            colunas = set(conn.scalars(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'reservas'")))
            assert not {"decidida_em", "decidida_por_id", "motivo_recusa"} & colunas
            base = {"s": sala_id, "p": admin_id, "h": h, "d": TERCA_REF}
            conn.execute(text(insert.format(extra_cols="", extra="")), base | {"i": "07:30", "f": "08:20", "st": "ativa"})
            conn.execute(
                text(insert.format(extra_cols=", cancelada_em, cancelada_por_id", extra=", now(), :p")),
                base | {"i": "07:30", "f": "08:20", "st": "cancelada"},
            )

        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            linhas = conn.execute(
                text("SELECT status, decidida_em, decidida_por_id, motivo_recusa FROM reservas ORDER BY id")
            ).all()
            assert linhas == [("aprovada", None, None, None), ("cancelada", None, None, None)]
            restricoes = _restricoes(conn)
            exclusao = restricoes["ex_reservas_sem_sobreposicao"]
            assert "'pendente'" in exclusao and "'aprovada'" in exclusao and "'ativa'" not in exclusao
            assert "ck_reservas_decisao" in restricoes
            indice = conn.scalar(text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_reservas_pendentes'"))
            assert "(data, inicio)" in indice and "pendente" in indice
            assert conn.scalar(text("SELECT column_default FROM information_schema.columns WHERE table_name = 'reservas' AND column_name = 'status'")).startswith("'pendente'")
            # Linhas criadas depois do upgrade, nos status novos (em datas diferentes para não sobrepor).
            d = TERCA_REF + timedelta(days=1)
            conn.execute(text(insert.format(extra_cols="", extra="")), base | {"d": d, "i": "07:30", "f": "08:20", "st": "pendente"})
            conn.execute(
                text(insert.format(extra_cols=", decidida_em, decidida_por_id, motivo_recusa", extra=", now(), :p, 'Sem vaga'")),
                base | {"d": d, "i": "07:30", "f": "08:20", "st": "recusada"},
            )
            conn.execute(text(insert.format(extra_cols="", extra="")), base | {"d": d, "i": "08:20", "f": "09:10", "st": "expirada"})

        command.downgrade(cfg, "-1")
        with engine.connect() as conn:
            colunas = set(conn.scalars(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'reservas'")))
            assert not {"decidida_em", "decidida_por_id", "motivo_recusa"} & colunas
            assert conn.scalar(text("SELECT to_regclass('ix_reservas_pendentes')")) is None
            linhas = conn.execute(
                text(
                    "SELECT status, cancelada_em IS NOT NULL, cancelada_por_id, motivo_cancelamento FROM reservas ORDER BY id"
                )
            ).all()
            assert linhas == [
                ("ativa", False, None, None),  # era aprovada
                ("cancelada", True, admin_id, None),
                ("ativa", False, None, None),  # era pendente
                ("cancelada", True, admin_id, "Sem vaga"),  # era recusada: motivo da recusa vira o do cancelamento
                ("cancelada", True, admin_id, None),  # era expirada: cancelada_por = quem criou
            ]
            exclusao = _restricoes(conn)["ex_reservas_sem_sobreposicao"]
            assert "'ativa'" in exclusao and "'pendente'" not in exclusao
    finally:
        command.upgrade(cfg, "head")
        engine.dispose()


# ---------------------------------------------------------------- restrições no banco
def _linha(db, sala_id, aulas, status: str, inicio=time(7, 30), fim=time(9, 10), **extra) -> Reserva:
    admin_id = db.scalar(select(Professor.id).where(Professor.rm == "admin"))
    from app.core.tempo import agora_tz

    if status == "cancelada":
        extra = {"cancelada_em": agora_tz(), "cancelada_por_id": admin_id} | extra
    if status == "recusada" and "decidida_em" not in extra:
        extra = {"decidida_em": agora_tz(), "decidida_por_id": admin_id} | extra
    return Reserva(
        sala_id=sala_id, professor_id=admin_id, criado_por_id=admin_id, data=TERCA_REF, inicio=inicio, fim=fim,
        horario_inicio_id=aulas["manha"][0], horario_fim_id=aulas["manha"][1], quantidade_aulas=2, status=status,
        **extra,
    )


@pytest.mark.parametrize(
    ("primeira", "segunda", "bloqueia"),
    [
        ("pendente", "pendente", True),
        ("pendente", "aprovada", True),
        ("aprovada", "pendente", True),
        ("aprovada", "aprovada", True),
        ("recusada", "pendente", False),
        ("expirada", "pendente", False),
        ("cancelada", "aprovada", False),
        ("pendente", "recusada", False),
        ("aprovada", "expirada", False),
        ("pendente", "cancelada", False),
    ],
)
def test_restricao_de_exclusao_vale_para_pendente_e_aprovada(db, sala_id, aulas, primeira, segunda, bloqueia):
    db.add(_linha(db, sala_id, aulas, primeira))
    db.commit()
    db.add(_linha(db, sala_id, aulas, segunda, inicio=time(8, 20), fim=time(10, 20)))
    if not bloqueia:
        db.commit()
        return
    with pytest.raises(IntegrityError) as erro:
        db.commit()
    db.rollback()
    assert erro.value.orig.sqlstate == "23P01"
    assert erro.value.orig.diag.constraint_name == "ex_reservas_sem_sobreposicao"


@pytest.mark.parametrize(
    ("status", "extra"),
    [
        ("recusada", {"decidida_em": None, "decidida_por_id": None}),  # recusa sem decisão
        ("pendente", {"motivo_recusa": "x"}),
        ("expirada", {"decidida_em": datetime(2030, 3, 1, 10, 0)}),
        ("aprovada", {"decidida_em": datetime(2030, 3, 1, 10, 0)}),  # decidida_em sem decidida_por
        ("aprovada", {"motivo_recusa": "x"}),
    ],
)
def test_ck_reservas_decisao(db, sala_id, aulas, status, extra):
    db.add(_linha(db, sala_id, aulas, status, **extra))
    with pytest.raises(IntegrityError) as erro:
        db.commit()
    db.rollback()
    assert erro.value.orig.sqlstate == "23514"
    assert erro.value.orig.diag.constraint_name == "ck_reservas_decisao"


def test_status_desconhecido_ou_ativa_recusado_pelo_banco(db, sala_id, aulas):
    db.add(_linha(db, sala_id, aulas, "ativa"))
    with pytest.raises(IntegrityError) as erro:
        db.commit()
    db.rollback()
    # 'ativa' viola o CHECK de status (e também o de decisão: nenhum ramo o aceita); o Postgres cita um deles
    assert erro.value.orig.sqlstate == "23514"
    assert erro.value.orig.diag.constraint_name in {"reservas_status_check", "ck_reservas_decisao"}
    with db.bind.connect() as conn:
        definicao = _restricoes(conn)["reservas_status_check"]
    assert "'ativa'" not in definicao and all(f"'{s}'" in definicao for s in ("pendente", "aprovada", "recusada", "expirada", "cancelada"))


# ---------------------------------------------------------------- status efetivo (Python e SQL)
INICIO = datetime.combine(TERCA_REF, time(7, 30))


@pytest.mark.parametrize(
    ("gravado", "agora", "efetivo"),
    [
        ("pendente", INICIO - timedelta(seconds=1), "pendente"),
        ("pendente", INICIO, "expirada"),  # na fronteira já expirou
        ("pendente", INICIO + timedelta(days=3), "expirada"),
        ("aprovada", INICIO + timedelta(days=3), "aprovada"),
        ("recusada", INICIO - timedelta(days=1), "recusada"),
        ("expirada", INICIO - timedelta(days=1), "expirada"),
        ("cancelada", INICIO, "cancelada"),
    ],
)
def test_status_efetivo_em_python_e_em_sql(db, sala_id, aulas, gravado, agora, efetivo):
    r = _linha(db, sala_id, aulas, gravado)
    assert status_efetivo(r, agora) == efetivo
    assert ocupa_horario(r, agora) is (efetivo in ("pendente", "aprovada"))
    db.add(r)
    db.commit()
    # A mesma regra em SQL: CASE, filtro por status efetivo e "ocupa o horário".
    assert db.scalar(select(status_efetivo_sql(agora)).where(Reserva.id == r.id)) == efetivo
    for valor in ("pendente", "aprovada", "recusada", "expirada", "cancelada"):
        achou = db.scalar(select(Reserva.id).where(Reserva.id == r.id, filtro_status([valor], agora)))
        assert (achou is not None) is (valor == efetivo), valor
    ocupa = db.scalar(select(Reserva.id).where(Reserva.id == r.id, ocupa_horario_sql(agora)))
    assert (ocupa is not None) is (efetivo in ("pendente", "aprovada"))
    # `ativa` (obsoleto) = pendente + aprovada; `todas` = qualquer um
    ativa = db.scalar(select(Reserva.id).where(Reserva.id == r.id, filtro_status(["ativa"], agora)))
    assert (ativa is not None) is (efetivo in ("pendente", "aprovada"))
    assert db.scalar(select(Reserva.id).where(Reserva.id == r.id, filtro_status(["cancelada", "todas"], agora))) == r.id


def test_relogio_controlado_decide_o_status_da_api(client, relogio, professor, sala_id, aulas):
    r = client.post("/reservas", headers=professor, json={"sala_id": sala_id, "data": TERCA_REF.isoformat(), "horario_ids": aulas["manha"][:1]})
    rid = r.json()["id"]
    relogio.definir(TERCA_REF, "07:29")
    assert client.get(f"/reservas/{rid}").json()["status"] == "pendente"
    relogio.definir(TERCA_REF, "07:30")
    assert client.get(f"/reservas/{rid}").json()["status"] == "expirada"


# ---------------------------------------------------------------- uma regra num lugar só
def _codigo_app() -> dict[str, str]:
    return {str(p.relative_to(PASTA_APP)): p.read_text(encoding="utf-8") for p in PASTA_APP.rglob("*.py")}


def test_literal_ativa_so_no_sinonimo_obsoleto_do_filtro():
    achados = {nome for nome, texto in _codigo_app().items() if re.search(r"[\"']ativa[\"']", texto)}
    assert achados == {"services/status_reserva.py"}


def test_status_comparado_cru_so_no_modulo_do_status_efetivo():
    achados = {
        nome
        for nome, texto in _codigo_app().items()
        if re.search(r"\.status\s*==|[\"']pendente[\"']\s*(==|!=)|(==|!=)\s*[\"']pendente[\"']", texto)
    }
    assert achados <= {"services/status_reserva.py"}, achados
