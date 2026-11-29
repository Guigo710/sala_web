"""Ticket 83 (rodada 6, ADR-0011): aprovar e recusar avulsa, ocorrência e série (com `recusar_ids`).

Relógio controlado: `relogio` em TERCA_REF (terça 05/03/2030) às 06:00; semestre "2030-1" (17 terças).
"""

import threading
import time as relogio_real
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.core.db import engine
from app.main import app
from app.models import Reserva
from tests.conftest import TERCA_REF, aprovar

TERCA = TERCA_REF.isoformat()
QUARTA = (TERCA_REF + timedelta(days=1)).isoformat()


def semana(k: int) -> str:
    return (TERCA_REF + timedelta(weeks=k)).isoformat()


def reservar(client, headers, sala_id, data, horario_ids, **extra):
    r = client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": data, "horario_ids": horario_ids, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def status_no_banco(db, *ids: int) -> list[str]:
    db.expire_all()
    linhas = dict(db.execute(select(Reserva.id, Reserva.status).where(Reserva.id.in_(ids))).all())
    return [linhas[i] for i in ids]


def serie(client, headers, sala_id, aulas, n: int, observacao: str | None = None) -> dict:
    corpo = {"sala_id": sala_id, "data_inicio": TERCA, "horario_ids": aulas["manha"][:2], "datas": [semana(k) for k in range(n)]}
    if observacao:
        corpo["observacao"] = observacao
    r = client.post("/reservas/recorrentes", headers=headers, json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- avulsa / ocorrência
def test_aprovar_pendente_e_tabela_de_status(client, relogio, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    p = reservar(client, professor, sala_id, QUARTA, [m[0]])
    x = aprovar(client, admin, p["id"])
    assert x["decidida_por"]["nome"] == "Administrador" and x["decidida_em"] is not None
    assert (x["motivo_recusa"], x["pode_decidir"], x["pode_cancelar"]) == (None, False, True)
    r = client.post(f"/reservas/{p['id']}/aprovar", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_JA_APROVADA")
    r = client.post(f"/reservas/{p['id']}/recusar", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_JA_APROVADA")

    recusada = reservar(client, professor, sala_id, QUARTA, [m[1]])
    assert client.post(f"/reservas/{recusada['id']}/recusar", headers=admin).status_code == 200
    for acao in ("aprovar", "recusar"):
        r = client.post(f"/reservas/{recusada['id']}/{acao}", headers=admin)
        assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_RECUSADA"), acao

    cancelada = reservar(client, professor, sala_id, QUARTA, [m[2]])
    client.post(f"/reservas/{cancelada['id']}/cancelar", headers=professor)
    for acao in ("aprovar", "recusar"):
        r = client.post(f"/reservas/{cancelada['id']}/{acao}", headers=admin)
        assert (r.status_code, r.json()["codigo"]) == (409, "RESERVA_JA_CANCELADA"), acao

    for acao in ("aprovar", "recusar"):
        assert client.post(f"/reservas/999999/{acao}", headers=admin).status_code == 404


@pytest.mark.parametrize("acao", ["aprovar", "recusar"])
def test_decidir_no_instante_do_inicio_expira(client, db, relogio, admin, professor, sala_id, aulas, acao):
    p = reservar(client, professor, sala_id, TERCA, [aulas["manha"][2]])  # 09:30
    relogio.definir(TERCA_REF, "09:30")
    r = client.post(f"/reservas/{p['id']}/{acao}", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_EXPIRADA")
    assert status_no_banco(db, p["id"]) == ["expirada"]
    r = client.post(f"/reservas/{p['id']}/{acao}", headers=admin)  # já gravada: mesmo 409
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_EXPIRADA")


@pytest.mark.parametrize("acao", ["aprovar", "recusar"])
def test_decidir_um_minuto_antes_do_inicio(client, relogio, admin, professor, sala_id, aulas, acao):
    p = reservar(client, professor, sala_id, TERCA, [aulas["manha"][2]])
    relogio.definir(TERCA_REF, "09:29")
    r = client.post(f"/reservas/{p['id']}/{acao}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == ("aprovada" if acao == "aprovar" else "recusada")


def test_recusar_com_motivo_libera_o_horario_e_o_professor_ve(client, relogio, admin, professor, novo_professor, sala_id, aulas):
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    p = reservar(client, professor, sala_id, QUARTA, m[:2])
    r = client.post(f"/reservas/{p['id']}/recusar", headers=admin, json={"motivo": "  Laboratório em manutenção  "})
    assert r.status_code == 200, r.text
    x = r.json()
    assert (x["status"], x["motivo_recusa"], x["decidida_por"]["nome"]) == ("recusada", "Laboratório em manutenção", "Administrador")
    assert (x["pode_cancelar"], x["pode_decidir"]) == (False, False)
    minhas = {y["id"]: y for y in client.get("/reservas/minhas", headers=professor).json()}
    assert minhas[p["id"]]["motivo_recusa"] == "Laboratório em manutenção"
    assert reservar(client, outro, sala_id, QUARTA, m[:2])["status"] == "pendente"


def test_recusar_motivo_opcional_vazio_e_longo(client, relogio, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    a = reservar(client, professor, sala_id, QUARTA, [m[0]])
    b = reservar(client, professor, sala_id, QUARTA, [m[1]])
    c = reservar(client, professor, sala_id, QUARTA, [m[2]])
    r = client.post(f"/reservas/{a['id']}/recusar", headers=admin, json={"motivo": "x" * 201})
    assert (r.status_code, r.json()["codigo"]) == (422, "VALIDACAO")
    assert client.post(f"/reservas/{a['id']}/recusar", headers=admin).json()["motivo_recusa"] is None
    assert client.post(f"/reservas/{b['id']}/recusar", headers=admin, json={"motivo": ""}).json()["motivo_recusa"] is None
    assert client.post(f"/reservas/{c['id']}/recusar", headers=admin, json={"motivo": None}).json()["motivo_recusa"] is None


def test_aprovar_exige_sala_e_conta_ativas_recusar_nao(client, relogio, admin, professor, novo_professor, sala_id, aulas):
    m = aulas["manha"]
    p = reservar(client, professor, sala_id, QUARTA, [m[0]])
    q = reservar(client, professor, sala_id, QUARTA, [m[1]])
    sala = client.get(f"/salas/{sala_id}").json()
    corpo = {k: sala[k] for k in ("nome", "tipo", "descricao", "capacidade", "localizacao")} | {"ativo": False}
    assert client.put(f"/salas/{sala_id}", headers=admin, json=corpo).status_code == 200
    r = client.post(f"/reservas/{p['id']}/aprovar", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (422, "SALA_INATIVA")
    assert client.get(f"/reservas/{p['id']}").json()["status"] == "pendente"
    assert client.post(f"/reservas/{p['id']}/recusar", headers=admin).json()["status"] == "recusada"
    assert client.put(f"/salas/{sala_id}", headers=admin, json=corpo | {"ativo": True}).status_code == 200

    prof = client.get("/auth/me", headers=professor).json()
    conta = {k: prof[k] for k in ("nome", "email", "papel")} | {"ativo": False}
    assert client.put(f"/professores/{prof['id']}", headers=admin, json=conta).status_code == 200
    r = client.post(f"/reservas/{q['id']}/aprovar", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (422, "PROFESSOR_INATIVO")
    # a pendente da conta desativada continua segurando o horário até alguém recusar
    assert client.get(f"/reservas/{q['id']}").json()["status"] == "pendente"
    assert client.post(f"/reservas/{q['id']}/recusar", headers=admin).json()["status"] == "recusada"


# ---------------------------------------------------------------- série
def test_serie_de_14_recusando_duas_datas(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas):
    criado = serie(client, professor, sala_id, aulas, 14)
    gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
    recusar = [ids[3], ids[7]]
    d = client.post(f"/reservas/grupos/{gid}/aprovar", headers=admin, json={"recusar_ids": recusar, "motivo": "Semana de provas"}).json()
    assert d["aprovadas_ids"] == [i for i in ids if i not in recusar]
    assert d["recusadas_ids"] == recusar
    g = d["grupo"]
    assert (g["ocorrencias_pendentes"], g["ocorrencias_aprovadas"], g["ocorrencias_ativas"]) == (0, 12, 12)
    por_id = {x["id"]: x for x in d["reservas"]}
    assert [x["data"] for x in d["reservas"]] == [semana(k) for k in range(14)]
    assert {por_id[i]["status"] for i in recusar} == {"recusada"}
    assert {por_id[i]["motivo_recusa"] for i in recusar} == {"Semana de provas"}  # admin vê o motivo
    assert sum(1 for x in d["reservas"] if x["status"] == "aprovada") == 12
    assert all(x["motivo_recusa"] is None for x in d["reservas"] if x["status"] == "aprovada")
    assert status_no_banco(db, *recusar) == ["recusada", "recusada"]
    # de novo: nada pendente → 200 com listas vazias
    d = client.post(f"/reservas/grupos/{gid}/aprovar", headers=admin).json()
    assert (d["aprovadas_ids"], d["recusadas_ids"]) == ([], [])


def test_serie_inteira_sem_corpo_e_ids_nao_pendentes_ignorados(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    criado = serie(client, professor, sala_id, aulas, 4)
    gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
    client.post(f"/reservas/{ids[0]}/cancelar", headers=professor)
    aprovar(client, admin, ids[1])
    d = client.post(f"/reservas/grupos/{gid}/aprovar", headers=admin, json={"recusar_ids": [ids[0], ids[1]]}).json()
    assert (d["aprovadas_ids"], d["recusadas_ids"]) == (ids[2:], [])
    assert [x["status"] for x in d["reservas"]] == ["cancelada", "aprovada", "aprovada", "aprovada"]


def test_serie_com_a_primeira_data_vencida(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas):
    criado = serie(client, professor, sala_id, aulas, 4)
    gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
    relogio.definir(TERCA_REF, "07:30")
    d = client.post(f"/reservas/grupos/{gid}/aprovar", headers=admin, json={"recusar_ids": [ids[0], ids[3]]}).json()
    assert (d["aprovadas_ids"], d["recusadas_ids"]) == (ids[1:3], [ids[3]])
    assert [x["status"] for x in d["reservas"]] == ["expirada", "aprovada", "aprovada", "recusada"]
    assert status_no_banco(db, ids[0]) == ["expirada"]


def test_recusar_ids_de_outro_grupo_ou_repetidos_nao_mexe_em_nada(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas):
    a = serie(client, professor, sala_id, aulas, 3)
    outra_sala = client.get("/salas", params={"busca": "Laboratório 02"}).json()[0]["id"]
    b = serie(client, professor, outra_sala, aulas, 2)
    ids_a = [x["id"] for x in a["reservas"]]
    avulsa = reservar(client, professor, sala_id, QUARTA, [aulas["manha"][0]])
    for intruso in (b["reservas"][0]["id"], avulsa["id"], 999999):
        r = client.post(f"/reservas/grupos/{a['grupo']['id']}/aprovar", headers=admin, json={"recusar_ids": [ids_a[0], intruso]})
        assert (r.status_code, r.json()["codigo"]) == (422, "RESERVA_FORA_DO_GRUPO")
    r = client.post(f"/reservas/grupos/{a['grupo']['id']}/aprovar", headers=admin, json={"recusar_ids": [ids_a[0], ids_a[0]]})
    assert (r.status_code, r.json()["codigo"]) == (422, "VALIDACAO")
    assert status_no_banco(db, *ids_a) == ["pendente"] * 3


def test_serie_com_sala_ou_conta_inativa(client, db, relogio, semestre_ref, admin, professor, sala_id, aulas):
    criado = serie(client, professor, sala_id, aulas, 3)
    gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
    relogio.definir(TERCA_REF, "07:30")  # a 1ª venceu: nem a expiração é gravada quando a aprovação falha
    sala = client.get(f"/salas/{sala_id}").json()
    corpo = {k: sala[k] for k in ("nome", "tipo", "descricao", "capacidade", "localizacao")} | {"ativo": False}
    client.put(f"/salas/{sala_id}", headers=admin, json=corpo)
    r = client.post(f"/reservas/grupos/{gid}/aprovar", headers=admin, json={"recusar_ids": [ids[1]]})
    assert (r.status_code, r.json()["codigo"]) == (422, "SALA_INATIVA")
    assert status_no_banco(db, *ids) == ["pendente"] * 3
    # recusar a série inteira funciona com a sala inativa
    d = client.post(f"/reservas/grupos/{gid}/recusar", headers=admin, json={"motivo": "Sala desativada"}).json()
    assert (d["aprovadas_ids"], d["recusadas_ids"]) == ([], ids[1:])
    assert [x["status"] for x in d["reservas"]] == ["expirada", "recusada", "recusada"]
    assert status_no_banco(db, *ids) == ["expirada", "recusada", "recusada"]
    d = client.post(f"/reservas/grupos/{gid}/recusar", headers=admin).json()
    assert (d["aprovadas_ids"], d["recusadas_ids"]) == ([], [])


def test_serie_de_conta_inativa(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    criado = serie(client, professor, sala_id, aulas, 2)
    prof = client.get("/auth/me", headers=professor).json()
    client.put(f"/professores/{prof['id']}", headers=admin, json={"nome": prof["nome"], "email": None, "papel": "professor", "ativo": False})
    r = client.post(f"/reservas/grupos/{criado['grupo']['id']}/aprovar", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (422, "PROFESSOR_INATIVO")


def test_grupo_inexistente_404(client, admin):
    for acao in ("aprovar", "recusar"):
        assert client.post(f"/reservas/grupos/999999/{acao}", headers=admin).status_code == 404


# ---------------------------------------------------------------- permissões
ROTAS_DECISAO = ["/reservas/{r}/aprovar", "/reservas/{r}/recusar", "/reservas/grupos/{g}/aprovar", "/reservas/grupos/{g}/recusar"]


@pytest.mark.parametrize("rota", ROTAS_DECISAO)
def test_decisao_so_admin(client, relogio, semestre_ref, professor, sala_id, aulas, rota):
    criado = serie(client, professor, sala_id, aulas, 1)
    caminho = rota.format(r=criado["reservas"][0]["id"], g=criado["grupo"]["id"])
    r = client.post(caminho, headers=professor)
    assert (r.status_code, r.json()["codigo"]) == (403, "SEM_PERMISSAO")
    r = client.post(caminho)
    assert (r.status_code, r.json()["codigo"]) == (401, "NAO_AUTENTICADO")
    assert client.get(f"/reservas/{criado['reservas'][0]['id']}").json()["status"] == "pendente"


# ---------------------------------------------------------------- travas e concorrência
def _em_segundo_plano(funcao):
    resultado = {}

    def alvo():
        with TestClient(app) as c:
            resultado["r"] = funcao(c)

    t = threading.Thread(target=alvo, daemon=True)
    t.start()
    return t, resultado


def _segurar_trava(sala):
    from app.services.reservas import CLASSE_TRAVA_SALA

    conexao = engine.connect()
    conexao.execute(text("SELECT pg_advisory_xact_lock(:c, :s)"), {"c": CLASSE_TRAVA_SALA, "s": sala})
    return conexao


def test_aprovar_pega_a_trava_da_sala_e_recusar_nao(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    a = reservar(client, professor, sala_id, QUARTA, [m[0]])
    b = reservar(client, professor, sala_id, QUARTA, [m[1]])
    criado = serie(client, professor, sala_id, aulas, 2)
    conexao = _segurar_trava(sala_id)
    try:
        assert client.post(f"/reservas/{b['id']}/recusar", headers=admin).status_code == 200  # não espera
        t1, r1 = _em_segundo_plano(lambda c: c.post(f"/reservas/{a['id']}/aprovar", headers=admin))
        t2, r2 = _em_segundo_plano(lambda c: c.post(f"/reservas/grupos/{criado['grupo']['id']}/aprovar", headers=admin))
        t1.join(1.0)
        t2.join(0.2)
        assert t1.is_alive() and t2.is_alive(), "aprovar deveria esperar a trava da sala"
        conexao.rollback()
    finally:
        conexao.close()
    t1.join(10)
    t2.join(10)
    assert r1["r"].status_code == 200 and r1["r"].json()["status"] == "aprovada"
    assert r2["r"].status_code == 200 and len(r2["r"].json()["aprovadas_ids"]) == 2


def _deadlocks() -> int:
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_stat_clear_snapshot()"))
        return conn.scalar(text("SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"))


def _disparar_em_paralelo(funcoes):
    barreira = threading.Barrier(len(funcoes))

    def tarefa(f):
        with TestClient(app) as c:
            barreira.wait()
            return f(c)

    with ThreadPoolExecutor(len(funcoes)) as ex:
        return list(ex.map(tarefa, funcoes))


def test_concorrencia_aprovar_serie_enquanto_outro_cria_sobre_ela(client, db, semestre_ref, admin, professor, novo_professor, sala_id, aulas):
    """Sem relógio: datas reais de 2030. Aprovar a série e criar por cima disputam a trava da sala."""
    m = aulas["manha"]
    profs = [novo_professor(f"disputa{i}")[0] for i in range(4)]
    antes = _deadlocks()
    for rodada in range(3):
        sala = client.get("/salas", params={"busca": f"Laboratório 0{rodada + 1}"}).json()[0]["id"]
        corpo = {"sala_id": sala, "data_inicio": TERCA, "horario_ids": m[:2], "datas": [semana(k) for k in range(6)]}
        criado = client.post("/reservas/recorrentes", headers=professor, json=corpo).json()
        gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]

        def aprovar_serie(c, gid=gid, ids=ids):
            return c.post(f"/reservas/grupos/{gid}/aprovar", headers=admin, json={"recusar_ids": [ids[2]]})

        def criar(i, sala=sala):
            return lambda c: c.post("/reservas", headers=profs[i], json={"sala_id": sala, "data": semana(i + 1), "horario_ids": [m[1]]})

        respostas = _disparar_em_paralelo([aprovar_serie, *[criar(i) for i in range(4)]])
        assert all(r.status_code != 500 for r in respostas), [r.text for r in respostas]
        decisao, *criacoes = respostas
        assert decisao.status_code == 200, decisao.text
        assert decisao.json()["recusadas_ids"] == [ids[2]] and len(decisao.json()["aprovadas_ids"]) == 5
        por_data = {semana(i + 1): r for i, r in enumerate(criacoes)}
        for data, r in por_data.items():
            if data == semana(2) and r.status_code == 201:
                continue  # chegou depois da recusa daquela data: o horário já estava livre
            assert (r.status_code, r.json()["codigo"]) == (409, "CONFLITO_RESERVA"), (data, r.text)
            assert r.json()["conflitos"][0]["status"] in ("pendente", "aprovada")
        db.expire_all()
        ocupam = db.scalar(
            select(func.count()).select_from(Reserva).where(Reserva.sala_id == sala, Reserva.status.in_(("pendente", "aprovada")))
        )
        assert ocupam == 5 + (1 if por_data[semana(2)].status_code == 201 else 0)
    for _ in range(20):  # as estatísticas do Postgres chegam com atraso; deadlock nunca pode aparecer
        if _deadlocks() != antes:
            break
        relogio_real.sleep(0.1)
    assert _deadlocks() == antes


def test_concorrencia_aprovar_avulsa_e_criar_na_mesma_sala(client, db, admin, professor, novo_professor, sala_id, aulas):
    m = aulas["manha"]
    outros = [novo_professor(f"corrida{i}")[0] for i in range(4)]
    sexta = (TERCA_REF + timedelta(days=3)).isoformat()
    alvos = [reservar(client, professor, sala_id, sexta, [m[k]])["id"] for k in range(3)]

    funcoes = [lambda c, rid=rid: c.post(f"/reservas/{rid}/aprovar", headers=admin) for rid in alvos]
    funcoes += [lambda c, i=i: c.post("/reservas", headers=outros[i], json={"sala_id": sala_id, "data": sexta, "horario_ids": m[i : i + 2]}) for i in range(4)]
    respostas = _disparar_em_paralelo(funcoes)
    assert [r.status_code for r in respostas[:3]] == [200, 200, 200], [r.text for r in respostas]
    # as três primeiras sobrepõem as solicitações (pendentes ou já aprovadas); a última pega a 4ª e a 5ª aulas, livres
    assert [r.status_code for r in respostas[3:]] == [409, 409, 409, 201], [r.text for r in respostas[3:]]
