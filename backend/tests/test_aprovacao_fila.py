"""Ticket 84 (rodada 6, ADR-0011): fila de solicitações (filtros e ordenação) e contador de pendentes.

Relógio controlado: `relogio` em TERCA_REF (terça 05/03/2030) às 06:00; semestre "2030-1" (17 terças).
"""

from datetime import date, timedelta

import pytest
from sqlalchemy import event

from app.core.db import engine
from tests.conftest import TERCA_REF, aprovar

TERCA = TERCA_REF.isoformat()
QUARTA = (TERCA_REF + timedelta(days=1)).isoformat()


def semana(k: int) -> str:
    return (TERCA_REF + timedelta(weeks=k)).isoformat()


def reservar(client, headers, sala_id, data, horario_ids, **extra):
    r = client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": data, "horario_ids": horario_ids, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def serie(client, headers, sala_id, horario_ids, n: int, data_inicio: str = TERCA, observacao: str | None = None) -> dict:
    inicio = date.fromisoformat(data_inicio)
    corpo = {
        "sala_id": sala_id,
        "data_inicio": data_inicio,
        "horario_ids": horario_ids,
        "datas": [(inicio + timedelta(weeks=k)).isoformat() for k in range(n)],
        "observacao": observacao,
    }
    r = client.post("/reservas/recorrentes", headers=headers, json=corpo)
    assert r.status_code == 201, r.text
    return r.json()


def fila(client, admin, **params) -> list[dict]:
    r = client.get("/reservas/solicitacoes", headers=admin, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def contagem(client, admin) -> dict:
    r = client.get("/reservas/solicitacoes/contagem", headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def chaves(itens) -> list[tuple]:
    return [(i["tipo"], i["reserva_id"] or i["grupo_recorrencia_id"]) for i in itens]


# ---------------------------------------------------------------- formato e ordenação
def test_urgencia_e_chegada(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    avulsa = reservar(client, professor, sala_id, QUARTA, [aulas["manha"][0]], observacao="Prova")  # amanhã 07:30
    s = serie(client, professor, sala_id, aulas["noite"][:2], 3, observacao="Lab noturno")  # começa hoje 19:00
    gid = s["grupo"]["id"]
    assert chaves(fila(client, admin)) == [("recorrente", gid), ("avulsa", avulsa["id"])]
    assert chaves(fila(client, admin, ordem="urgencia")) == [("recorrente", gid), ("avulsa", avulsa["id"])]
    assert chaves(fila(client, admin, ordem="chegada")) == [("avulsa", avulsa["id"]), ("recorrente", gid)]

    item_serie, item_avulsa = fila(client, admin)
    assert item_serie == item_serie | {
        "tipo": "recorrente",
        "reserva_id": None,
        "grupo_recorrencia_id": gid,
        "sala": s["grupo"]["sala"],
        "professor": s["grupo"]["professor"],
        "criado_por": s["grupo"]["professor"],
        "criado_em": s["grupo"]["criado_em"],
        "dia_semana": 2,
        "inicio": "19:00",
        "fim": "20:40",
        "observacao": "Lab noturno",
        "primeira_data": semana(0),
        "ultima_data": semana(2),
        "pendentes": 3,
        "expira_em": f"{TERCA}T19:00:00-03:00",
    }
    assert [r["data"] for r in item_serie["reservas"]] == [semana(k) for k in range(3)]
    assert all(r["status"] == "pendente" and r["pode_decidir"] and r["pode_cancelar"] for r in item_serie["reservas"])
    assert item_avulsa["tipo"] == "avulsa" and item_avulsa["grupo_recorrencia_id"] is None
    assert (item_avulsa["primeira_data"], item_avulsa["ultima_data"], item_avulsa["pendentes"]) == (QUARTA, QUARTA, 1)
    assert item_avulsa["expira_em"] == f"{QUARTA}T07:30:00-03:00" and item_avulsa["dia_semana"] == 3
    assert [r["id"] for r in item_avulsa["reservas"]] == [avulsa["id"]]
    assert item_avulsa["observacao"] == "Prova"
    with pytest.raises(KeyError):
        _ = item_avulsa["rm"]


def test_reserva_do_admin_nao_entra_na_fila(client, relogio, admin, novo_professor, sala_id, aulas):
    _, prof = novo_professor("dono1")
    reservar(client, admin, sala_id, QUARTA, [aulas["manha"][0]], professor_id=prof["id"])
    assert fila(client, admin) == []
    assert contagem(client, admin) == {"solicitacoes": 0, "reservas": 0, "proxima_expiracao": None}


def test_serie_com_recusadas_e_primeira_vencida(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    s = serie(client, professor, sala_id, aulas["manha"][:2], 14)
    ids = [x["id"] for x in s["reservas"]]
    for rid in (ids[5], ids[9]):
        assert client.post(f"/reservas/{rid}/recusar", headers=admin).status_code == 200
    relogio.definir(TERCA_REF, "07:30")  # a 1ª ocorrência venceu
    (item,) = fila(client, admin)
    assert item["pendentes"] == 11
    assert item["primeira_data"] == semana(1) and item["ultima_data"] == semana(13)
    assert item["expira_em"] == f"{semana(1)}T07:30:00-03:00"
    assert [r["id"] for r in item["reservas"]] == [i for i in ids[1:] if i not in (ids[5], ids[9])]
    assert contagem(client, admin) == {"solicitacoes": 1, "reservas": 11, "proxima_expiracao": f"{semana(1)}T07:30:00-03:00"}


def test_item_some_quando_tudo_e_decidido_cancelado_ou_vence(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    s = serie(client, professor, sala_id, m[:2], 3)
    ids = [x["id"] for x in s["reservas"]]
    a = reservar(client, professor, sala_id, QUARTA, [m[0]])
    b = reservar(client, professor, sala_id, QUARTA, [m[1]])
    c = reservar(client, professor, sala_id, QUARTA, [m[2]])
    assert contagem(client, admin)["solicitacoes"] == 4
    aprovar(client, admin, ids[0])
    client.post(f"/reservas/{ids[1]}/recusar", headers=admin)
    client.post(f"/reservas/{ids[2]}/cancelar", headers=professor)
    aprovar(client, admin, a["id"])
    client.post(f"/reservas/{b['id']}/cancelar", headers=professor)
    assert chaves(fila(client, admin)) == [("avulsa", c["id"])]
    relogio.definir(TERCA_REF + timedelta(days=1), "09:30")  # a última vence (sem nenhuma escrita)
    assert fila(client, admin) == []
    assert contagem(client, admin) == {"solicitacoes": 0, "reservas": 0, "proxima_expiracao": None}
    # continua gravada pendente: a fila só lê
    assert client.get(f"/reservas/{c['id']}").json()["status"] == "expirada"


# ---------------------------------------------------------------- filtros
@pytest.fixture
def varias(client, relogio, semestre_ref, admin, professor, novo_professor, aulas):
    outro, conta_outro = novo_professor("outro1", "Outro Professor")
    salas = {s["nome"]: s["id"] for s in client.get("/salas").json()}
    lab1, lab2 = salas["Laboratório 01"], salas["Laboratório 02"]
    m = aulas["manha"]
    eu = client.get("/auth/me", headers=professor).json()
    itens = {
        "avulsa_lab1": ("avulsa", reservar(client, professor, lab1, QUARTA, [m[0]])["id"]),
        "avulsa_lab2_outro": ("avulsa", reservar(client, outro, lab2, semana(3), [m[0]])["id"]),
        "serie_lab1": ("recorrente", serie(client, professor, lab1, m[2:4], 3)["grupo"]["id"]),  # 05/03, 12/03, 19/03
        "serie_lab2_outro": ("recorrente", serie(client, outro, lab2, m[2:4], 2, data_inicio=semana(4))["grupo"]["id"]),
    }
    return itens, {"lab1": lab1, "lab2": lab2, "eu": eu["id"], "outro": conta_outro["id"]}


def test_filtros_combinados_com_e(client, admin, varias):
    itens, ids = varias

    def conjunto(**params):
        return set(chaves(fila(client, admin, **params)))

    def de(*nomes):
        return {itens[n] for n in nomes}

    assert conjunto() == de(*itens)
    assert conjunto(sala_id=ids["lab1"]) == de("avulsa_lab1", "serie_lab1")
    assert conjunto(sala_id=[ids["lab1"], ids["lab2"]]) == de(*itens)
    assert conjunto(professor_id=ids["outro"]) == de("avulsa_lab2_outro", "serie_lab2_outro")
    assert conjunto(tipo="avulsa") == de("avulsa_lab1", "avulsa_lab2_outro")
    assert conjunto(tipo="recorrente", sala_id=ids["lab2"]) == de("serie_lab2_outro")
    assert conjunto(tipo="avulsa", professor_id=ids["eu"], sala_id=ids["lab2"]) == set()
    # período: item com alguma ocorrência pendente em [de, ate]
    assert conjunto(de=semana(3)) == de("avulsa_lab2_outro", "serie_lab2_outro")
    assert conjunto(ate=QUARTA) == de("avulsa_lab1", "serie_lab1")
    assert conjunto(de=semana(2), ate=semana(3)) == de("serie_lab1", "avulsa_lab2_outro")
    assert conjunto(de=semana(2), ate=semana(3), tipo="recorrente") == de("serie_lab1")
    # o item recorrente continua com todas as ocorrências pendentes, não só as do período
    (item,) = fila(client, admin, de=semana(2), ate=semana(2))
    assert item["pendentes"] == 3


def test_parametros_invalidos(client, admin):
    r = client.get("/reservas/solicitacoes", headers=admin, params={"de": "2030-03-10", "ate": "2030-03-01"})
    assert (r.status_code, r.json()["codigo"]) == (422, "INTERVALO_INVALIDO")
    for params in ({"tipo": "semanal"}, {"ordem": "nome"}, {"de": "ontem"}, {"sala_id": "x"}):
        r = client.get("/reservas/solicitacoes", headers=admin, params=params)
        assert (r.status_code, r.json()["codigo"]) == (422, "VALIDACAO"), params


def test_contador_bate_com_a_fila(client, admin, varias):
    itens = fila(client, admin)
    c = contagem(client, admin)
    assert c["solicitacoes"] == len(itens) == 4
    assert c["reservas"] == sum(i["pendentes"] for i in itens) == 1 + 1 + 3 + 2
    assert c["proxima_expiracao"] == min(i["expira_em"] for i in itens) == f"{TERCA}T09:30:00-03:00"


def test_fila_vazia(client, admin):
    assert fila(client, admin) == []
    assert contagem(client, admin) == {"solicitacoes": 0, "reservas": 0, "proxima_expiracao": None}


@pytest.mark.parametrize("rota", ["/reservas/solicitacoes", "/reservas/solicitacoes/contagem"])
def test_fila_so_admin(client, professor, rota):
    r = client.get(rota, headers=professor)
    assert (r.status_code, r.json()["codigo"]) == (403, "SEM_PERMISSAO")
    r = client.get(rota)
    assert (r.status_code, r.json()["codigo"]) == (401, "NAO_AUTENTICADO")


# ---------------------------------------------------------------- sem N+1
@pytest.fixture
def contar_consultas():
    contagem_ = {"n": 0}

    def ouvir(_conn, _cursor, sql, *_a):
        if sql.lstrip().upper().startswith("SELECT"):
            contagem_["n"] += 1

    event.listen(engine, "before_cursor_execute", ouvir)
    yield contagem_
    event.remove(engine, "before_cursor_execute", ouvir)


def test_fila_e_contador_com_numero_fixo_de_consultas(client, relogio, semestre_ref, admin, professor, novo_professor, aulas, contar_consultas):
    salas = [s["id"] for s in client.get("/salas").json()]
    m = aulas["manha"]

    def medir(rota):
        contar_consultas["n"] = 0
        assert client.get(rota, headers=admin).status_code == 200
        return contar_consultas["n"]

    reservar(client, professor, salas[0], QUARTA, [m[0]])
    um = (medir("/reservas/solicitacoes"), medir("/reservas/solicitacoes/contagem"))
    for i, sala in enumerate(salas[1:7]):
        dono, _ = novo_professor(f"fila{i}")
        reservar(client, dono, sala, QUARTA, [m[i % 5]])
        serie(client, dono, sala, m[2:4] if i % 5 < 2 else m[:1], 4, data_inicio=semana(1))
    assert len(fila(client, admin)) == 13
    muitos = (medir("/reservas/solicitacoes"), medir("/reservas/solicitacoes/contagem"))
    assert muitos == um, (um, muitos)
    assert um[0] <= 2 and um[1] <= 2  # usuário do token + uma consulta
