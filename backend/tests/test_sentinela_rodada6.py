"""Sentinela, rodada 6 (ticket 89): concorrência, fronteira da expiração e segurança da aprovação (ADR-0011).

Complementa os testes do Forge (`test_aprovacao_*`): corridas entre decisões, cancelamento e criação; expiração no
segundo exato do início; vazamento de RM e de `motivo_recusa`; campos de decisão no corpo; filtro obsoleto `ativa`;
IDOR; abuso de série longa (o admin recusa tudo com um clique).

Relógio controlado (`relogio`): terça 05/03/2030 (TERCA_REF), semestre "2030-1". O relógio é trocado no módulo
`app.core.tempo`, então vale também nas threads dos testes de concorrência.
"""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

import app.core.tempo as tempo
from app.core.db import engine
from app.main import app
from app.models import Reserva
from tests.conftest import TERCA_REF

TERCA = TERCA_REF.isoformat()
QUARTA = (TERCA_REF + timedelta(days=1)).isoformat()
RODADAS = 5


# ---------------------------------------------------------------- apoio
def semana(k: int) -> str:
    return (TERCA_REF + timedelta(weeks=k)).isoformat()


def reservar(client, headers, sala_id, data, horario_ids, esperado=201, **extra):
    r = client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": data, "horario_ids": horario_ids, **extra})
    assert r.status_code == esperado, r.text
    return r.json()


def serie(client, headers, sala_id, horario_ids, datas, **extra):
    corpo = {"sala_id": sala_id, "data_inicio": datas[0], "horario_ids": horario_ids, "datas": datas, **extra}
    r = client.post("/reservas/recorrentes", headers=headers, json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def linha(db, reserva_id: int) -> Reserva:
    db.expire_all()
    return db.get(Reserva, reserva_id)


def _disparar_em_paralelo(funcoes):
    """Cada função recebe o seu TestClient; todas partem juntas (barreira)."""
    barreira = threading.Barrier(len(funcoes))

    def tarefa(f):
        with TestClient(app) as c:
            barreira.wait()
            return f(c)

    with ThreadPoolExecutor(len(funcoes)) as ex:
        return list(ex.map(tarefa, funcoes))


def _deadlocks() -> int:
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_stat_clear_snapshot()"))
        return conn.scalar(text("SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"))


@pytest.fixture
def sem_deadlock():
    """Falha se o contador de deadlocks do banco de teste subir durante o teste."""
    antes = _deadlocks()
    yield
    for _ in range(20):  # as estatísticas do Postgres chegam com atraso
        if _deadlocks() != antes:
            break
        time.sleep(0.1)
    assert _deadlocks() == antes, "deadlock detectado no Postgres"


def _sem_500(respostas):
    assert all(r.status_code < 500 for r in respostas), [r.text for r in respostas]


def _codigo(r) -> tuple[int, str | None]:
    return r.status_code, (r.json().get("codigo") if r.status_code >= 400 else None)


# ---------------------------------------------------------------- concorrência
def test_concorrencia_duas_aprovacoes_e_uma_recusa_da_mesma_solicitacao(client, db, relogio, admin, professor, sala_id, aulas, sem_deadlock):
    """Dois admins aprovam e um terceiro recusa a mesma pendente ao mesmo tempo: só uma decisão vale."""
    m = aulas["manha"]
    for rodada in range(RODADAS):
        p = reservar(client, professor, sala_id, semana(rodada), [m[rodada % 5]])
        funcoes = [
            lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/aprovar", headers=admin),
            lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/aprovar", headers=admin),
            lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/recusar", headers=admin, json={"motivo": "corrida"}),
        ]
        respostas = _disparar_em_paralelo(funcoes)
        _sem_500(respostas)
        vencedoras = [r for r in respostas if r.status_code == 200]
        assert len(vencedoras) == 1, [r.text for r in respostas]
        final = vencedoras[0].json()["status"]
        perdedoras = {_codigo(r) for r in respostas if r.status_code != 200}
        esperado = {(409, "SOLICITACAO_JA_APROVADA")} if final == "aprovada" else {(409, "SOLICITACAO_RECUSADA")}
        assert perdedoras == esperado, (final, perdedoras)
        r = linha(db, p["id"])
        assert r.status == final and r.decidida_em is not None
        assert (r.motivo_recusa == "corrida") == (final == "recusada")


def test_concorrencia_decisoes_simultaneas_da_mesma_serie(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas, sem_deadlock):
    """Aprovar série × aprovar série (recusando uma data) × recusar série: um item decide tudo, os outros não acham pendentes."""
    m = aulas["manha"]
    for rodada in range(RODADAS):
        criado = serie(client, professor, sala_id, [m[rodada % 5]], [semana(k) for k in range(6)])
        gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
        funcoes = [
            lambda c, g=gid: c.post(f"/reservas/grupos/{g}/aprovar", headers=admin),
            lambda c, g=gid, i=ids: c.post(f"/reservas/grupos/{g}/aprovar", headers=admin, json={"recusar_ids": [i[1]]}),
            lambda c, g=gid: c.post(f"/reservas/grupos/{g}/recusar", headers=admin, json={"motivo": "tudo"}),
            lambda c, i=ids: c.post(f"/reservas/{i[3]}/aprovar", headers=admin),
        ]
        respostas = _disparar_em_paralelo(funcoes)
        _sem_500(respostas)
        assert all(r.status_code == 200 for r in respostas[:3]), [r.text for r in respostas]
        decididas = [x for r in respostas[:3] for x in r.json()["aprovadas_ids"] + r.json()["recusadas_ids"]]
        avulsa = respostas[3]
        if avulsa.status_code == 200:
            decididas.append(ids[3])
        else:
            assert _codigo(avulsa) in {(409, "SOLICITACAO_JA_APROVADA"), (409, "SOLICITACAO_RECUSADA")}
        assert sorted(decididas) == sorted(ids), "cada ocorrência decidida exatamente uma vez"
        db.expire_all()
        status = db.scalars(select(Reserva.status).where(Reserva.grupo_recorrencia_id == gid)).all()
        assert set(status) <= {"aprovada", "recusada"} and len(status) == 6


def test_concorrencia_recusar_e_cancelar_a_mesma_pendente(client, db, relogio, admin, professor, sala_id, aulas, sem_deadlock):
    m = aulas["manha"]
    for rodada in range(RODADAS):
        p = reservar(client, professor, sala_id, semana(rodada), [m[rodada % 5]])
        respostas = _disparar_em_paralelo(
            [
                lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/recusar", headers=admin, json={"motivo": "não"}),
                lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/cancelar", headers=professor, json={"motivo": "desisti"}),
            ]
        )
        _sem_500(respostas)
        recusa, cancela = respostas
        assert sorted([recusa.status_code, cancela.status_code]) == [200, 409], [r.text for r in respostas]
        r = linha(db, p["id"])
        if recusa.status_code == 200:
            assert _codigo(cancela) == (409, "SOLICITACAO_RECUSADA")
            assert r.status == "recusada" and r.cancelada_em is None and r.decidida_em is not None
        else:
            assert _codigo(recusa) == (409, "RESERVA_JA_CANCELADA")
            assert r.status == "cancelada" and r.decidida_em is None and r.motivo_recusa is None


def test_concorrencia_recusar_enquanto_outro_cria_por_cima(client, db, relogio, admin, professor, novo_professor, sala_id, aulas, sem_deadlock):
    """Recusar não pega a trava da sala: a criação por cima recebe 409 (antes) ou 201 (depois), nunca 500 nem duas."""
    m = aulas["manha"]
    outros = [novo_professor(f"porcima{i}")[0] for i in range(3)]
    for rodada in range(RODADAS):
        data = semana(rodada)
        p = reservar(client, professor, sala_id, data, m[:2])
        funcoes = [lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/recusar", headers=admin)]
        funcoes += [
            lambda c, h=h, d=data: c.post("/reservas", headers=h, json={"sala_id": sala_id, "data": d, "horario_ids": [m[1]]})
            for h in outros
        ]
        respostas = _disparar_em_paralelo(funcoes)
        _sem_500(respostas)
        assert respostas[0].status_code == 200
        criadas = [r for r in respostas[1:] if r.status_code == 201]
        assert len(criadas) <= 1, [r.text for r in respostas]
        for r in respostas[1:]:
            if r.status_code == 409:
                assert r.json()["codigo"] == "CONFLITO_RESERVA"
                assert r.json()["conflitos"][0]["status"] == "pendente"
        db.expire_all()
        ocupam = db.scalar(
            select(func.count())
            .select_from(Reserva)
            .where(Reserva.sala_id == sala_id, Reserva.data == date.fromisoformat(data), Reserva.status.in_(("pendente", "aprovada")))
        )
        assert ocupam == len(criadas)


def test_concorrencia_cancelar_serie_e_aprovar_serie(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas, sem_deadlock):
    m = aulas["manha"]
    for rodada in range(RODADAS):
        criado = serie(client, professor, sala_id, [m[rodada % 5]], [semana(k) for k in range(5)])
        gid = criado["grupo"]["id"]
        aprova, cancela = _disparar_em_paralelo(
            [
                lambda c, g=gid: c.post(f"/reservas/grupos/{g}/aprovar", headers=admin),
                lambda c, g=gid: c.post(f"/reservas/grupos/{g}/cancelar", headers=professor),
            ]
        )
        _sem_500([aprova, cancela])
        assert aprova.status_code == 200 and cancela.status_code == 200
        # Uma das duas pega tudo primeiro; a outra vê as linhas já mudadas (FOR UPDATE reavalia o filtro).
        assert len(aprova.json()["aprovadas_ids"]) in (0, 5)
        assert cancela.json()["canceladas"] == 5  # pendente ou aprovada futura: cancela de qualquer jeito
        db.expire_all()
        assert set(db.scalars(select(Reserva.status).where(Reserva.grupo_recorrencia_id == gid))) == {"cancelada"}


def test_concorrencia_na_fronteira_exata_da_expiracao(client, db, relogio, admin, professor, novo_professor, sala_id, aulas, sem_deadlock):
    """Às 07:30:00 a pendente 07:30–09:10 vence. Ao mesmo tempo: aprovar, recusar, cancelar e duas criações às 08:20."""
    m = aulas["manha"]
    b, _ = novo_professor("fronteirab")
    c_, _ = novo_professor("fronteirac")
    for rodada in range(RODADAS):
        dia = TERCA_REF + timedelta(weeks=rodada)
        relogio.definir(dia, "06:00")
        p = reservar(client, professor, sala_id, dia.isoformat(), m[:2])  # 07:30–09:10
        relogio.instante = datetime(dia.year, dia.month, dia.day, 7, 30, 0, tzinfo=tempo.fuso())
        corpo = {"sala_id": sala_id, "data": dia.isoformat(), "horario_ids": [m[1]]}  # 08:20, ainda não começou
        respostas = _disparar_em_paralelo(
            [
                lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/aprovar", headers=admin),
                lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/recusar", headers=admin),
                lambda c, rid=p["id"]: c.post(f"/reservas/{rid}/cancelar", headers=professor),
                lambda c: c.post("/reservas", headers=b, json=corpo),
                lambda c: c.post("/reservas", headers=c_, json=corpo),
            ]
        )
        _sem_500(respostas)
        assert [_codigo(r) for r in respostas[:3]] == [(409, "SOLICITACAO_EXPIRADA")] * 3, [r.text for r in respostas]
        criacoes = sorted(r.status_code for r in respostas[3:])
        assert criacoes == [201, 409], [r.text for r in respostas[3:]]
        perdeu = next(r for r in respostas[3:] if r.status_code == 409).json()
        assert perdeu["codigo"] == "CONFLITO_RESERVA" and perdeu["conflitos"][0]["status"] == "pendente"
        assert perdeu["conflitos"][0]["reserva_id"] != p["id"], "a vencida não pode ser conflito"
        assert linha(db, p["id"]).status == "expirada"


# ---------------------------------------------------------------- fronteira da expiração (segundos)
def _em(dia: date, h: int, mi: int, s: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, h, mi, s, tzinfo=tempo.fuso())


def test_fronteira_no_segundo_exato(client, db, relogio, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    p = reservar(client, professor, sala_id, TERCA, [m[2]])  # 09:30
    q = reservar(client, professor, sala_id, TERCA, [m[3]])  # 10:20

    relogio.instante = _em(TERCA_REF, 9, 29, 59)
    assert client.get(f"/reservas/{p['id']}").json()["status"] == "pendente"
    assert client.get("/reservas/solicitacoes/contagem", headers=admin).json()["reservas"] == 2

    relogio.instante = _em(TERCA_REF, 9, 30, 0)
    # Leitura: expirada, sai da fila e do contador, o horário aparece livre; nada é gravado.
    assert client.get(f"/reservas/{p['id']}").json()["status"] == "expirada"
    assert client.get(f"/reservas/{p['id']}", headers=professor).json()["pode_cancelar"] is False
    assert [i["reserva_id"] for i in client.get("/reservas/solicitacoes", headers=admin).json()] == [q["id"]]
    assert client.get("/reservas/solicitacoes/contagem", headers=admin).json()["solicitacoes"] == 1
    assert [r["id"] for r in client.get("/reservas", params={"data": TERCA, "sala_id": sala_id}).json()] == [q["id"]]
    assert [r["id"] for r in client.get("/reservas", params={"data": TERCA, "status": "ativa"}).json()] == [q["id"]]
    assert linha(db, p["id"]).status == "pendente"

    # Cancelar a vencida (dono ou admin): 409 SOLICITACAO_EXPIRADA e a linha passa a `expirada`.
    r = client.post(f"/reservas/{p['id']}/cancelar", headers=professor)
    assert _codigo(r) == (409, "SOLICITACAO_EXPIRADA")
    assert linha(db, p["id"]).status == "expirada"
    r = client.post(f"/reservas/{p['id']}/cancelar", headers=admin)
    assert _codigo(r) == (409, "SOLICITACAO_EXPIRADA")

    # Criar exatamente no início é DATA_PASSADA (data + inicio <= agora).
    r = client.post("/reservas", headers=admin, json={"sala_id": sala_id, "data": TERCA, "horario_ids": [m[2]]})
    assert _codigo(r) == (422, "DATA_PASSADA")

    # A outra (10:20) continua decidível até 10:19:59.
    relogio.instante = _em(TERCA_REF, 10, 19, 59)
    assert client.post(f"/reservas/{q['id']}/aprovar", headers=admin).status_code == 200


def test_cancelar_serie_na_fronteira_nao_toca_a_ocorrencia_vencida(client, db, relogio, semestre_ref, professor, sala_id, aulas):
    m = aulas["manha"]
    criado = serie(client, professor, sala_id, [m[0]], [semana(k) for k in range(3)])
    relogio.instante = _em(TERCA_REF, 7, 30, 0)
    r = client.post(f"/reservas/grupos/{criado['grupo']['id']}/cancelar", headers=professor)
    assert r.status_code == 200 and r.json()["canceladas"] == 2
    primeira = linha(db, criado["reservas"][0]["id"])
    assert primeira.status == "pendente" and primeira.cancelada_em is None  # sem escrita; efetivo = expirada
    assert client.get(f"/reservas/{primeira.id}").json()["status"] == "expirada"


# ---------------------------------------------------------------- segurança
CAMPOS_FORJADOS = {
    "status": "aprovada",
    "decidida_por_id": 1,
    "decidida_em": "2030-01-01T00:00:00-03:00",
    "motivo_recusa": "forjado",
    "criado_por_id": 1,
    "cancelada_em": "2030-01-01T00:00:00-03:00",
    "grupo_recorrencia_id": 1,
    "id": 999,
}


def test_professor_nao_se_aprova_mandando_status_no_corpo(client, db, relogio, semestre_ref, professor, novo_professor, sala_id, aulas):
    m = aulas["manha"]
    eu = client.get("/auth/me", headers=professor).json()
    r = reservar(client, professor, sala_id, QUARTA, [m[0]], **CAMPOS_FORJADOS)
    assert r["status"] == "pendente" and r["decidida_por"] is None and r["decidida_em"] is None
    assert r["motivo_recusa"] is None and r["cancelada_em"] is None and r["grupo_recorrencia_id"] is None
    assert r["criado_por"]["id"] == eu["id"] and r["id"] != 999
    gravada = linha(db, r["id"])
    assert (gravada.status, gravada.decidida_por_id, gravada.criado_por_id) == ("pendente", None, eu["id"])

    criado = serie(client, professor, sala_id, [m[1]], [semana(k) for k in range(2)], **CAMPOS_FORJADOS)
    assert {x["status"] for x in criado["reservas"]} == {"pendente"}
    assert all(x["decidida_por"] is None for x in criado["reservas"])
    fila = client.get("/reservas/solicitacoes", headers=token_admin(client)).json()
    assert len(fila) == 2


def token_admin(client):
    r = client.post("/auth/login", json={"rm": "admin", "senha": "senhaAdmin123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def cenario_recusa(client, relogio, semestre_ref, admin, novo_professor, sala_id, aulas):
    """Ana (RM rmsecretoana) com uma avulsa recusada com motivo, uma pendente e uma série com uma data recusada."""
    m = aulas["manha"]
    ana, ana_u = novo_professor("rmsecretoana", "Ana Dona")
    beto, _ = novo_professor("rmsecretobeto", "Beto Outro")
    recusada = reservar(client, ana, sala_id, QUARTA, [m[0]])
    r = client.post(f"/reservas/{recusada['id']}/recusar", headers=admin, json={"motivo": "MOTIVO-SIGILOSO-1"})
    assert r.status_code == 200
    pendente = reservar(client, ana, sala_id, QUARTA, [m[1]])
    criado = serie(client, ana, sala_id, [m[2]], [semana(k) for k in range(3)])
    ids = [x["id"] for x in criado["reservas"]]
    r = client.post(
        f"/reservas/grupos/{criado['grupo']['id']}/aprovar", headers=admin, json={"recusar_ids": [ids[1]], "motivo": "MOTIVO-SIGILOSO-2"}
    )
    assert r.status_code == 200
    return {
        "ana": ana,
        "ana_u": ana_u,
        "beto": beto,
        "recusada": recusada["id"],
        "pendente": pendente["id"],
        "grupo": criado["grupo"]["id"],
        "serie_recusada": ids[1],
    }


def _corpos_publicos(client, cen, headers, sala_id, aulas):
    """Respostas que visitante e outro professor recebem sobre as reservas de Ana."""
    m = aulas["manha"]
    corpos = [
        client.get("/reservas", headers=headers, params={"data": QUARTA, "status": "todas"}).text,
        client.get("/reservas", headers=headers, params={"de": TERCA, "ate": semana(3), "status": "recusada"}).text,
        client.get("/reservas", headers=headers, params={"mes": QUARTA[:7], "status": ["ativa", "recusada"]}).text,
        client.get(f"/reservas/{cen['recusada']}", headers=headers).text,
        client.get(f"/reservas/{cen['serie_recusada']}", headers=headers).text,
        client.get(f"/salas/{sala_id}/disponibilidade", headers=headers, params={"data": QUARTA}).text,
        client.get(f"/salas/{sala_id}/disponibilidade", headers=headers, params={"data": TERCA}).text,
    ]
    if headers:
        corpos.append(client.get("/reservas/minhas", headers=headers, params={"status": "todas", "periodo": "todas"}).text)
        corpos.append(client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": QUARTA, "horario_ids": m[:2]}).text)
        corpos.append(
            client.post("/reservas/recorrentes/previa", headers=headers, json={"sala_id": sala_id, "data_inicio": TERCA, "horario_ids": [m[2]]}).text
        )
        corpos.append(client.get(f"/reservas/grupos/{cen['grupo']}", headers=headers).text)
    return corpos


def test_motivo_recusa_e_rm_nao_vazam_para_visitante_nem_outro_professor(client, cenario_recusa, sala_id, aulas):
    cen = cenario_recusa
    for headers in (None, cen["beto"]):
        for corpo in _corpos_publicos(client, cen, headers, sala_id, aulas):
            assert "MOTIVO-SIGILOSO" not in corpo
            assert "rmsecreto" not in corpo
    # Os objetos vêm, com o campo nulo (o resto da reserva é público).
    r = client.get(f"/reservas/{cen['recusada']}").json()
    assert r["status"] == "recusada" and r["motivo_recusa"] is None
    assert client.get(f"/reservas/grupos/{cen['grupo']}", headers=cen["beto"]).status_code == 403


def test_dono_e_admin_veem_o_motivo(client, cenario_recusa, admin):
    cen = cenario_recusa
    for headers in (cen["ana"], admin):
        assert client.get(f"/reservas/{cen['recusada']}", headers=headers).json()["motivo_recusa"] == "MOTIVO-SIGILOSO-1"
        grupo = client.get(f"/reservas/grupos/{cen['grupo']}", headers=headers).json()
        assert {r["motivo_recusa"] for r in grupo["reservas"]} == {None, "MOTIVO-SIGILOSO-2"}
    minhas = client.get("/reservas/minhas", headers=cen["ana"]).json()
    assert {r["motivo_recusa"] for r in minhas if r["status"] == "recusada"} == {"MOTIVO-SIGILOSO-1", "MOTIVO-SIGILOSO-2"}


def test_rm_nunca_aparece_nem_para_o_admin_fora_do_cadastro(client, cenario_recusa, admin, sala_id, aulas):
    """Fila, contador, decisões e agenda do admin também usam `PessoaResumo` (sem RM)."""
    cen = cenario_recusa
    m = aulas["manha"]
    nova = reservar(client, cen["ana"], sala_id, semana(4), [m[4]])
    corpos = [
        client.get("/reservas/solicitacoes", headers=admin).text,
        client.get("/reservas/solicitacoes/contagem", headers=admin).text,
        client.get("/reservas", headers=admin, params={"data": QUARTA, "status": "todas"}).text,
        client.get(f"/reservas/grupos/{cen['grupo']}", headers=admin).text,
        client.get("/reservas/minhas", headers=cen["ana"], params={"status": "todas"}).text,
        client.post(f"/reservas/{nova['id']}/aprovar", headers=admin).text,
        client.post(f"/reservas/{cen['pendente']}/recusar", headers=admin, json={"motivo": "x"}).text,
        client.post(f"/reservas/grupos/{cen['grupo']}/recusar", headers=admin).text,
        json.dumps(nova),
    ]
    for corpo in corpos:
        assert "rmsecreto" not in corpo


def test_filtro_ativa_obsoleto_nao_vaza_nada(client, db, relogio, admin, professor, novo_professor, sala_id, aulas):
    """`status=ativa` = pendente (efetiva) + aprovada; nunca recusada, cancelada, expirada nem pendente vencida."""
    m = aulas["manha"]
    pend = reservar(client, professor, sala_id, TERCA, [m[2]])  # 09:30, vai vencer
    pend_futura = reservar(client, professor, sala_id, TERCA, [m[4]])  # 11:10
    aprov = reservar(client, admin, sala_id, TERCA, [m[3]])
    rec = reservar(client, professor, sala_id, QUARTA, [m[0]])
    client.post(f"/reservas/{rec['id']}/recusar", headers=admin, json={"motivo": "MOTIVO-ATIVA"})
    canc = reservar(client, professor, sala_id, QUARTA, [m[1]])
    client.post(f"/reservas/{canc['id']}/cancelar", headers=professor)
    expirada_gravada = reservar(client, professor, sala_id, TERCA, [m[0]])  # 07:30
    relogio.definir(TERCA_REF, "09:30")
    client.post(f"/reservas/{expirada_gravada['id']}/aprovar", headers=admin)  # grava `expirada`
    assert linha(db, pend["id"]).status == "pendente"  # vencida, mas não gravada

    periodo = {"de": TERCA, "ate": QUARTA}
    for headers in (None, professor, admin):
        resp = client.get("/reservas", headers=headers, params={**periodo, "status": "ativa"}).json()
        assert sorted(r["id"] for r in resp) == sorted([pend_futura["id"], aprov["id"]])
        padrao = client.get("/reservas", headers=headers, params=periodo).json()
        assert sorted(r["id"] for r in padrao) == sorted(r["id"] for r in resp)
        todas = client.get("/reservas", headers=headers, params={**periodo, "status": "todas"}).json()
        assert "ativa" not in {r["status"] for r in todas}
        uniao = client.get("/reservas", headers=headers, params={**periodo, "status": ["ativa", "recusada"]}).json()
        assert sorted(r["id"] for r in uniao) == sorted([pend_futura["id"], aprov["id"], rec["id"]])
        motivo = {r["id"]: r["motivo_recusa"] for r in uniao}[rec["id"]]
        assert motivo == (None if headers is None else "MOTIVO-ATIVA")  # visitante não; dona e admin sim
    minhas = client.get("/reservas/minhas", headers=professor, params={"status": "ativa", "periodo": "todas"}).json()
    assert sorted(r["id"] for r in minhas) == [pend_futura["id"]]
    assert client.get("/reservas", params={**periodo, "status": "ATIVA"}).status_code == 422


def test_idor_professor_nao_mexe_no_pedido_de_outro(client, db, relogio, semestre_ref, professor, novo_professor, sala_id, aulas):
    m = aulas["manha"]
    outro, _ = novo_professor("intruso")
    p = reservar(client, professor, sala_id, QUARTA, [m[0]])
    criado = serie(client, professor, sala_id, [m[1]], [semana(k) for k in range(2)])
    gid = criado["grupo"]["id"]
    for caminho in (f"/reservas/{p['id']}/cancelar", f"/reservas/grupos/{gid}/cancelar"):
        assert _codigo(client.post(caminho, headers=outro)) == (403, "SEM_PERMISSAO")
    for caminho in (f"/reservas/{p['id']}/aprovar", f"/reservas/{p['id']}/recusar", f"/reservas/grupos/{gid}/aprovar", f"/reservas/grupos/{gid}/recusar"):
        assert _codigo(client.post(caminho, headers=outro)) == (403, "SEM_PERMISSAO")
        assert _codigo(client.post(caminho, headers=professor)) == (403, "SEM_PERMISSAO")  # nem a própria
    assert _codigo(client.get(f"/reservas/grupos/{gid}", headers=outro)) == (403, "SEM_PERMISSAO")
    assert client.get("/reservas/minhas", headers=outro, params={"status": "todas", "periodo": "todas"}).json() == []
    for rota in ("/reservas/solicitacoes", "/reservas/solicitacoes/contagem"):
        assert _codigo(client.get(rota, headers=outro)) == (403, "SEM_PERMISSAO")
        assert _codigo(client.get(rota)) == (401, "NAO_AUTENTICADO")
    db.expire_all()
    assert set(db.scalars(select(Reserva.status))) == {"pendente"}


def test_abuso_serie_de_20_datas_e_admin_recusa_com_um_clique(client, relogio, admin, professor, sala_id, aulas):
    """ADR-0011 (consequências): um professor pode segurar muitas datas; o admin desfaz com uma chamada."""
    m = aulas["manha"]
    r = client.post("/semestres", headers=admin, json={"nome": "2030-1", "data_inicio": "2030-02-04", "data_fim": "2030-06-25"})
    assert r.status_code == 201
    relogio.definir(date(2030, 2, 1), "06:00")
    segunda = date(2030, 2, 4)
    corpo = {"sala_id": sala_id, "data_inicio": segunda.isoformat(), "horario_ids": m}
    inicio = time.perf_counter()
    previa = client.post("/reservas/recorrentes/previa", headers=professor, json=corpo).json()
    datas = [o["data"] for o in previa["ocorrencias"] if o["livre"]][:20]
    assert len(datas) == 20
    criado = serie(client, professor, sala_id, m, datas)
    gasto = time.perf_counter() - inicio
    print(f"\n[abuso] prévia + confirmação de 20 datas × 5 aulas: {gasto * 1000:.0f} ms")
    assert gasto < 10, "uma série longa deve sair em poucos segundos"
    contagem = client.get("/reservas/solicitacoes/contagem", headers=admin).json()
    assert (contagem["solicitacoes"], contagem["reservas"]) == (1, 20)
    assert contagem["proxima_expiracao"].startswith("2030-02-04T07:30")
    inicio = time.perf_counter()
    r = client.post(f"/reservas/grupos/{criado['grupo']['id']}/recusar", headers=admin, json={"motivo": "abuso"})
    print(f"[abuso] recusar a série inteira: {(time.perf_counter() - inicio) * 1000:.0f} ms")
    assert r.status_code == 200 and len(r.json()["recusadas_ids"]) == 20
    assert client.get("/reservas/solicitacoes/contagem", headers=admin).json()["solicitacoes"] == 0
    livres = client.get(f"/salas/{sala_id}/disponibilidade", params={"data": datas[-1]}).json()["aulas"]
    assert all(a["livre"] for a in livres if a["horario"]["id"] in m)
