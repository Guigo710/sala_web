"""Ticket 81 (rodada 6, ADR-0011): status inicial, conflito contra pendentes e expiração preguiçosa na criação.

Relógio controlado: `relogio` em TERCA_REF (terça 05/03/2030) às 06:00; semestre "2030-1" em `semestre_ref`.
Grade da manhã: 1ª 07:30–08:20, 2ª 08:20–09:10, 3ª 09:30–10:20.
"""

from datetime import timedelta

from sqlalchemy import select

from app.models import Reserva
from tests.conftest import TERCA_REF, aprovar

TERCA = TERCA_REF.isoformat()


def reservar(client, headers, sala_id, data, horario_ids, **extra):
    return client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": data, "horario_ids": horario_ids, **extra})


def status_no_banco(db, reserva_id: int) -> str:
    db.expire_all()
    return db.scalar(select(Reserva.status).where(Reserva.id == reserva_id))


def semana(k: int) -> str:
    return (TERCA_REF + timedelta(weeks=k)).isoformat()


# ---------------------------------------------------------------- status inicial
def test_professor_cria_pendente(client, relogio, professor, sala_id, aulas):
    r = reservar(client, professor, sala_id, TERCA, aulas["manha"][:2])
    assert r.status_code == 201, r.text
    x = r.json()
    assert x["status"] == "pendente"
    assert (x["decidida_em"], x["decidida_por"], x["motivo_recusa"]) == (None, None, None)
    assert x["criado_por"] == x["professor"] == {"id": x["professor"]["id"], "nome": "Professor Um"}
    assert x["pode_cancelar"] is True and x["pode_decidir"] is False


def test_admin_cria_aprovada_com_e_sem_professor_id(client, relogio, admin, novo_professor, sala_id, aulas):
    _, prof = novo_professor("dona1", "Dona")
    m = aulas["manha"]
    proprio = reservar(client, admin, sala_id, TERCA, [m[0]])
    em_nome = reservar(client, admin, sala_id, TERCA, [m[1]], professor_id=prof["id"])
    for r in (proprio, em_nome):
        assert r.status_code == 201, r.text
        x = r.json()
        assert x["status"] == "aprovada"
        assert x["decidida_por"]["nome"] == "Administrador" and x["criado_por"]["nome"] == "Administrador"
        assert x["decidida_em"] == x["criado_em"]  # mesmo instante (now() da transação)
        assert x["pode_decidir"] is False
    assert em_nome.json()["professor"] == {"id": prof["id"], "nome": "Dona"}


def test_recorrente_do_professor_toda_pendente_e_do_admin_toda_aprovada(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    outra = client.get("/salas", params={"busca": "Laboratório 02"}).json()[0]["id"]
    datas = [semana(k) for k in range(3)]
    for headers, sala, esperado in ((professor, sala_id, "pendente"), (admin, outra, "aprovada")):
        corpo = {"sala_id": sala, "data_inicio": TERCA, "horario_ids": aulas["manha"][:2], "datas": datas}
        r = client.post("/reservas/recorrentes", headers=headers, json=corpo)
        assert r.status_code == 201, r.text
        assert {x["status"] for x in r.json()["reservas"]} == {esperado}
        g = r.json()["grupo"]
        assert g["ocorrencias_ativas"] == 3
        assert (g["ocorrencias_pendentes"], g["ocorrencias_aprovadas"]) == ((3, 0) if esperado == "pendente" else (0, 3))


# ---------------------------------------------------------------- conflito contra pendentes
def test_pendente_segura_o_horario_para_professor_e_admin(client, relogio, admin, professor, novo_professor, sala_id, aulas):
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    pendente = reservar(client, professor, sala_id, TERCA, m[:2]).json()
    for headers in (outro, admin):
        r = reservar(client, headers, sala_id, TERCA, [m[1]])
        assert r.status_code == 409, r.text
        corpo = r.json()
        assert (corpo["codigo"], corpo["detail"]) == ("CONFLITO_RESERVA", "Sala não disponível neste horário.")
        (c,) = corpo["conflitos"]
        assert (c["reserva_id"], c["status"]) == (pendente["id"], "pendente")
        assert c["professor"]["nome"] == "Professor Um" and "rm" not in c["professor"]
    aprovar(client, admin, pendente["id"])
    r = reservar(client, outro, sala_id, TERCA, [m[1]])
    assert r.status_code == 409 and r.json()["conflitos"][0]["status"] == "aprovada"


def test_previa_conta_pendentes_e_ignora_pendente_vencida(client, relogio, semestre_ref, admin, professor, novo_professor, sala_id, aulas):
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    hoje = reservar(client, professor, sala_id, TERCA, m[:2]).json()  # 07:30–09:10, vence às 07:30
    semana2 = reservar(client, professor, sala_id, semana(2), m[:2]).json()
    corpo = {"sala_id": sala_id, "data_inicio": TERCA, "horario_ids": [m[1]]}  # 08:20–09:10

    p = client.post("/reservas/recorrentes/previa", headers=outro, json=corpo).json()
    ocupadas = {o["data"]: o["conflitos"] for o in p["ocorrencias"] if not o["livre"]}
    assert sorted(ocupadas) == [TERCA, semana(2)]
    assert [(c["reserva_id"], c["status"]) for c in ocupadas[semana(2)]] == [(semana2["id"], "pendente")]

    relogio.definir(TERCA_REF, "08:00")  # a pendente de hoje venceu; a 2ª aula ainda não começou
    p = client.post("/reservas/recorrentes/previa", headers=outro, json=corpo).json()
    assert [o["data"] for o in p["ocorrencias"] if not o["livre"]] == [semana(2)]
    assert status_no_banco_api(client, hoje["id"]) == "expirada"


def status_no_banco_api(client, reserva_id: int) -> str:
    return client.get(f"/reservas/{reserva_id}").json()["status"]


# ---------------------------------------------------------------- expiração preguiçosa
def test_caso_das_oito_horas_grava_expirada_e_cria(client, db, relogio, professor, novo_professor, sala_id, aulas):
    """Pendente 07:30–09:10 sem resposta; às 08:00 outro professor pede só a 2ª aula (08:20–09:10)."""
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    antiga = reservar(client, professor, sala_id, TERCA, m[:2]).json()
    relogio.definir(TERCA_REF, "08:00")
    assert status_no_banco(db, antiga["id"]) == "pendente"  # ninguém gravou nada ainda (GETs não escrevem)

    r = reservar(client, outro, sala_id, TERCA, [m[1]])
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pendente"
    assert status_no_banco(db, antiga["id"]) == "expirada"
    assert client.get(f"/reservas/{antiga['id']}").json()["status"] == "expirada"


def test_sem_a_expiracao_o_insert_bateria_na_restricao(client, db, relogio, professor, novo_professor, sala_id, aulas, monkeypatch):
    """Prova de que a expiração é necessária: desligada, a restrição de exclusão (23P01) recusa o INSERT."""
    from app.services import reservas as servico

    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    antiga = reservar(client, professor, sala_id, TERCA, m[:2]).json()
    relogio.definir(TERCA_REF, "08:00")
    monkeypatch.setattr(servico, "expirar_vencidas", lambda *a, **k: [])

    r = reservar(client, outro, sala_id, TERCA, [m[1]])
    assert (r.status_code, r.json()["codigo"]) == (409, "CONFLITO_RESERVA")
    assert status_no_banco(db, antiga["id"]) == "pendente"


def test_expiracao_na_confirmacao_da_recorrencia(client, db, relogio, semestre_ref, professor, novo_professor, sala_id, aulas):
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    antiga = reservar(client, professor, sala_id, TERCA, m[:2]).json()
    relogio.definir(TERCA_REF, "08:00")
    corpo = {"sala_id": sala_id, "data_inicio": TERCA, "horario_ids": [m[1]], "datas": [TERCA, semana(1)]}
    r = client.post("/reservas/recorrentes", headers=outro, json=corpo)
    assert r.status_code == 201, r.text
    assert status_no_banco(db, antiga["id"]) == "expirada"


def test_conflito_nao_grava_a_expiracao_e_nao_lista_a_vencida(client, db, relogio, professor, novo_professor, admin, sala_id, aulas):
    """409 desfaz a transação inteira: a vencida continua pendente no banco (a leitura já a mostra expirada)."""
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    vencida = reservar(client, professor, sala_id, TERCA, m[:2]).json()  # 07:30–09:10
    aprovada = reservar(client, admin, sala_id, TERCA, [m[2]]).json()  # 09:30–10:20
    relogio.definir(TERCA_REF, "08:00")
    r = reservar(client, outro, sala_id, TERCA, m[1:3])  # 08:20–10:20: sobrepõe as duas
    assert (r.status_code, r.json()["codigo"]) == (409, "CONFLITO_RESERVA")
    assert [(c["reserva_id"], c["status"]) for c in r.json()["conflitos"]] == [(aprovada["id"], "aprovada")]
    assert status_no_banco(db, vencida["id"]) == "pendente"


# ---------------------------------------------------------------- disponibilidade e salas livres
def test_disponibilidade_mostra_pendente_e_libera_a_vencida(client, relogio, admin, professor, sala_id, aulas):
    m = aulas["manha"]
    pendente = reservar(client, professor, sala_id, TERCA, [m[0]]).json()
    aprovada = reservar(client, admin, sala_id, TERCA, [m[2]]).json()

    def aula(ordem):
        disp = client.get(f"/salas/{sala_id}/disponibilidade", params={"data": TERCA}).json()
        return {a["horario"]["id"]: a for a in disp["aulas"]}[m[ordem]]

    a = aula(0)
    assert a["livre"] is False and a["reserva"]["id"] == pendente["id"] and a["reserva"]["status"] == "pendente"
    assert set(a["reserva"]) == {"id", "professor", "inicio", "fim", "status"}
    assert aula(2)["reserva"]["status"] == "aprovada"
    relogio.definir(TERCA_REF, "07:30")
    a = aula(0)
    assert (a["livre"], a["passou"], a["reserva"]) == (True, True, None)
    assert aula(2)["livre"] is False


def test_salas_livres_exclui_pendente_nao_vencida(client, relogio, professor, sala_id, aulas):
    m = aulas["manha"]
    reservar(client, professor, sala_id, TERCA, [m[0]])

    def livres():
        params = {"data": TERCA, "horario_ids": [m[0]], "busca": "Laboratório 01"}
        return [s["id"] for s in client.get("/salas", params=params).json()]

    assert sala_id not in livres()
    relogio.definir(TERCA_REF, "07:30")
    assert sala_id in livres()
