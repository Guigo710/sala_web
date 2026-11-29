"""Ticket 82 (rodada 6, ADR-0011): `Reserva` 1.5, filtros de status, "Minhas reservas", cancelamento de pendente.

Relógio controlado: `relogio` em TERCA_REF (terça 05/03/2030) às 06:00.
"""

from datetime import timedelta

import pytest
from sqlalchemy import event, select

from app.core.db import engine
from app.models import Reserva
from tests.conftest import TERCA_REF, aprovar

TERCA = TERCA_REF.isoformat()
QUARTA = (TERCA_REF + timedelta(days=1)).isoformat()


def reservar(client, headers, sala_id, data, horario_ids, **extra):
    r = client.post("/reservas", headers=headers, json={"sala_id": sala_id, "data": data, "horario_ids": horario_ids, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def status_no_banco(db, reserva_id: int) -> str:
    db.expire_all()
    return db.scalar(select(Reserva.status).where(Reserva.id == reserva_id))


@pytest.fixture
def cenario(client, relogio, admin, professor, sala_id, aulas):
    """Uma reserva de cada status efetivo, todas do Professor Um na terça (vencida = pendente às 07:30)."""
    m = aulas["manha"]
    ids = {
        "vencida": reservar(client, professor, sala_id, TERCA, [m[0]])["id"],  # 07:30, vence às 07:30
        "pendente": reservar(client, professor, sala_id, TERCA, [m[2]])["id"],  # 09:30
        "aprovada": reservar(client, professor, sala_id, TERCA, [m[3]])["id"],  # 10:20
        "recusada": reservar(client, professor, sala_id, TERCA, [m[4]])["id"],  # 11:10
        "cancelada": reservar(client, professor, sala_id, TERCA, [m[1]])["id"],  # 08:20
    }
    aprovar(client, admin, ids["aprovada"])
    r = client.post(f"/reservas/{ids['recusada']}/recusar", headers=admin, json={"motivo": "Sala em manutenção"})
    assert r.status_code == 200, r.text
    assert client.post(f"/reservas/{ids['cancelada']}/cancelar", headers=professor).status_code == 200
    relogio.definir(TERCA_REF, "08:00")
    return ids


def _ids(client, rota="/reservas", headers=None, **params) -> set[int]:
    r = client.get(rota, headers=headers or {}, params=params)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


# ---------------------------------------------------------------- filtros de status
def test_agenda_padrao_e_filtros_pelo_status_efetivo(client, db, cenario):
    c = cenario
    assert _ids(client, data=TERCA) == {c["pendente"], c["aprovada"]}
    assert _ids(client, data=TERCA, status="expirada") == {c["vencida"]}
    assert status_no_banco(db, c["vencida"]) == "pendente"  # expirada só na leitura
    assert _ids(client, data=TERCA, status="pendente") == {c["pendente"]}
    assert _ids(client, data=TERCA, status="ativa") == {c["pendente"], c["aprovada"]}
    assert _ids(client, data=TERCA, status=["recusada", "cancelada"]) == {c["recusada"], c["cancelada"]}
    assert _ids(client, data=TERCA, status=["todas", "pendente"]) == set(c.values())
    statuses = {x["id"]: x["status"] for x in client.get("/reservas", params={"data": TERCA, "status": "todas"}).json()}
    assert statuses == {v: k if k != "vencida" else "expirada" for k, v in c.items()}
    r = client.get("/reservas", params={"data": TERCA, "status": "confirmada"})
    assert (r.status_code, r.json()["codigo"]) == (422, "VALIDACAO")


def test_minhas_padrao_mostra_decisoes_e_esconde_cancelada(client, cenario, professor):
    c = cenario
    todas = {"vencida", "pendente", "aprovada", "recusada"}
    assert _ids(client, "/reservas/minhas", professor) == {c[k] for k in todas}
    assert _ids(client, "/reservas/minhas", professor, status="cancelada") == {c["cancelada"]}
    assert _ids(client, "/reservas/minhas", professor, status="ativa") == {c["pendente"], c["aprovada"]}
    r = client.get("/reservas/minhas", headers=professor, params={"status": "xyz"})
    assert (r.status_code, r.json()["codigo"]) == (422, "VALIDACAO")


def test_motivo_recusa_so_para_dono_e_admin(client, cenario, professor, admin, novo_professor):
    rid = cenario["recusada"]
    minhas = {x["id"]: x for x in client.get("/reservas/minhas", headers=professor).json()}
    assert minhas[rid]["status"] == "recusada" and minhas[rid]["motivo_recusa"] == "Sala em manutenção"
    assert minhas[rid]["decidida_por"]["nome"] == "Administrador" and minhas[rid]["decidida_em"]
    outro, _ = novo_professor("curioso")

    def motivo(headers=None):
        return client.get(f"/reservas/{rid}", headers=headers or {}).json()["motivo_recusa"]

    assert (motivo(), motivo(outro), motivo(professor), motivo(admin)) == (None, None, "Sala em manutenção", "Sala em manutenção")
    agenda = client.get("/reservas", headers=outro, params={"data": TERCA, "status": "recusada"}).json()
    assert [x["motivo_recusa"] for x in agenda] == [None]


# ---------------------------------------------------------------- pode_cancelar × pode_decidir
# (visitante, dono, outro professor, admin) → (pode_cancelar, pode_decidir)
TABELA = {
    "pendente": [(False, False), (True, False), (False, False), (True, True)],
    "aprovada": [(False, False), (True, False), (False, False), (True, False)],
    "aprovada_iniciada": [(False, False), (False, False), (False, False), (True, False)],
    "vencida": [(False, False)] * 4,
    "recusada": [(False, False)] * 4,
    "cancelada": [(False, False)] * 4,
}


@pytest.mark.parametrize("caso", sorted(TABELA))
def test_pode_cancelar_e_pode_decidir_por_perfil(client, relogio, cenario, professor, admin, novo_professor, caso):
    outro, _ = novo_professor("vizinho")
    rid = cenario["aprovada" if caso == "aprovada_iniciada" else caso]
    if caso == "aprovada_iniciada":
        relogio.definir(TERCA_REF, "10:20")
    obtido = []
    for headers in (None, professor, outro, admin):
        x = client.get(f"/reservas/{rid}", headers=headers or {}).json()
        obtido.append((x["pode_cancelar"], x["pode_decidir"]))
        # a lista usa a mesma regra (um "agora" só por resposta)
        lista = {y["id"]: y for y in client.get("/reservas", headers=headers or {}, params={"data": TERCA, "status": "todas"}).json()}
        assert (lista[rid]["pode_cancelar"], lista[rid]["pode_decidir"]) == obtido[-1]
    assert obtido == TABELA[caso]


# ---------------------------------------------------------------- cancelamento
def test_professor_cancela_a_propria_pendente_e_libera_o_horario(client, relogio, professor, novo_professor, sala_id, aulas):
    outro, _ = novo_professor("segundo")
    m = aulas["manha"]
    p = reservar(client, professor, sala_id, QUARTA, m[:2])
    r = client.post(f"/reservas/{p['id']}/cancelar", headers=professor, json={"motivo": "Desisti"})
    assert r.status_code == 200, r.text
    x = r.json()
    assert (x["status"], x["motivo_cancelamento"], x["decidida_em"], x["decidida_por"]) == ("cancelada", "Desisti", None, None)
    assert x["pode_cancelar"] is False
    assert reservar(client, outro, sala_id, QUARTA, m[:2])["status"] == "pendente"


def test_cancelar_aprovada_mantem_a_decisao(client, relogio, admin, professor, sala_id, aulas):
    p = reservar(client, professor, sala_id, QUARTA, aulas["manha"][:1])
    aprovada = aprovar(client, admin, p["id"])
    x = client.post(f"/reservas/{p['id']}/cancelar", headers=professor).json()
    assert x["status"] == "cancelada"
    assert (x["decidida_em"], x["decidida_por"]) == (aprovada["decidida_em"], aprovada["decidida_por"])


@pytest.mark.parametrize("quem", ["professor", "admin"])
def test_cancelar_por_status(client, db, request, cenario, quem):
    headers = request.getfixturevalue(quem)
    c = cenario
    r = client.post(f"/reservas/{c['vencida']}/cancelar", headers=headers)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_EXPIRADA")
    assert r.json()["detail"] == "O horário desta solicitação já começou; ela expirou e o horário foi liberado."
    assert status_no_banco(db, c["vencida"]) == "expirada"  # gravada antes de responder
    r = client.post(f"/reservas/{c['vencida']}/cancelar", headers=headers)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_EXPIRADA")
    r = client.post(f"/reservas/{c['recusada']}/cancelar", headers=headers)
    assert (r.status_code, r.json()["codigo"]) == (409, "SOLICITACAO_RECUSADA")
    r = client.post(f"/reservas/{c['cancelada']}/cancelar", headers=headers)
    assert (r.status_code, r.json()["codigo"]) == (409, "RESERVA_JA_CANCELADA")
    assert status_no_banco(db, c["recusada"]) == "recusada"


def test_ja_iniciada_so_para_professor_em_aprovada(client, relogio, cenario, professor, admin):
    relogio.definir(TERCA_REF, "10:20")
    r = client.post(f"/reservas/{cenario['aprovada']}/cancelar", headers=professor)
    assert (r.status_code, r.json()["codigo"]) == (422, "RESERVA_JA_INICIADA")
    r = client.post(f"/reservas/{cenario['aprovada']}/cancelar", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "cancelada"


def test_cancelar_de_outro_professor_403_antes_do_status(client, cenario, novo_professor):
    outro, _ = novo_professor("vizinho")
    for k in ("vencida", "recusada", "pendente"):
        r = client.post(f"/reservas/{cenario[k]}/cancelar", headers=outro)
        assert (r.status_code, r.json()["codigo"]) == (403, "SEM_PERMISSAO"), k


# ---------------------------------------------------------------- grupos
def test_grupo_conta_pelo_status_efetivo_e_cancela_pendentes_e_aprovadas(client, relogio, semestre_ref, admin, professor, sala_id, aulas):
    datas = [(TERCA_REF + timedelta(weeks=k)).isoformat() for k in range(4)]
    corpo = {"sala_id": sala_id, "data_inicio": TERCA, "horario_ids": aulas["manha"][:2], "datas": datas}
    criado = client.post("/reservas/recorrentes", headers=professor, json=corpo).json()
    gid, ids = criado["grupo"]["id"], [x["id"] for x in criado["reservas"]]
    aprovar(client, admin, ids[2])
    relogio.definir(TERCA_REF, "07:30")  # a 1ª ocorrência venceu
    g = client.get(f"/reservas/grupos/{gid}", headers=professor).json()["grupo"]
    assert (g["total_ocorrencias"], g["ocorrencias_ativas"], g["ocorrencias_pendentes"], g["ocorrencias_aprovadas"]) == (4, 3, 2, 1)
    r = client.post(f"/reservas/grupos/{gid}/cancelar", headers=professor)
    assert r.json()["reservas_ids"] == ids[1:]
    detalhe = client.get(f"/reservas/grupos/{gid}", headers=professor).json()
    assert [x["status"] for x in detalhe["reservas"]] == ["expirada", "cancelada", "cancelada", "cancelada"]
    assert detalhe["grupo"]["ocorrencias_ativas"] == 0


# ---------------------------------------------------------------- exclusão de professor
def test_admin_que_decidiu_nao_pode_ser_excluido(client, relogio, admin, professor, novo_professor, sala_id, aulas):
    outro_admin, conta = novo_professor("admin2", "Outro Admin", papel="admin")
    p = reservar(client, professor, sala_id, QUARTA, aulas["manha"][:1])
    aprovar(client, outro_admin, p["id"])
    r = client.delete(f"/professores/{conta['id']}", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (409, "PROFESSOR_COM_RESERVAS")


def test_fk_da_decisao_tambem_traduzida(client, db, relogio, admin, professor, novo_professor, sala_id, aulas, monkeypatch):
    """Corrida: sem a pré-checagem, a FK reservas_decidida_por_id_fkey dá o mesmo 409."""
    from app.services import professores as servico

    outro_admin, conta = novo_professor("admin2", "Outro Admin", papel="admin")
    p = reservar(client, professor, sala_id, QUARTA, aulas["manha"][:1])
    aprovar(client, outro_admin, p["id"])
    monkeypatch.setattr(servico, "exists", lambda: _Falso())
    r = client.delete(f"/professores/{conta['id']}", headers=admin)
    assert (r.status_code, r.json()["codigo"]) == (409, "PROFESSOR_COM_RESERVAS")


class _Falso:
    """`exists()` de mentira: a pré-checagem sempre responde "sem vínculos"."""

    def where(self, *_a):
        return self

    def __or__(self, _outro):
        from sqlalchemy import false

        return false()


# ---------------------------------------------------------------- GET nunca escreve
def test_nenhuma_leitura_escreve_no_banco(client, db, relogio, semestre_ref, cenario, professor, admin, sala_id, aulas):
    escritas: list[str] = []

    def ouvir(_conn, _cursor, sql, *_a):
        if not sql.lstrip().upper().startswith(("SELECT", "SET", "SHOW", "BEGIN", "COMMIT", "ROLLBACK")):
            escritas.append(sql)

    corpo_previa = {"sala_id": sala_id, "data_inicio": QUARTA, "horario_ids": aulas["manha"][:1]}
    event.listen(engine, "before_cursor_execute", ouvir)
    try:
        for headers in ({}, professor, admin):
            for _ in range(2):
                client.get("/reservas", headers=headers, params={"data": TERCA, "status": "todas"})
                client.get(f"/reservas/{cenario['vencida']}", headers=headers)
                client.get(f"/salas/{sala_id}/disponibilidade", headers=headers, params={"data": TERCA})
                client.get("/salas", headers=headers, params={"data": TERCA, "horario_ids": aulas["manha"][0]})
        client.get("/reservas/minhas", headers=professor, params={"periodo": "todas", "status": "todas"})
        client.get("/reservas/solicitacoes", headers=admin)
        client.get("/reservas/solicitacoes/contagem", headers=admin)
        client.post("/reservas/recorrentes/previa", headers=professor, json=corpo_previa)
    finally:
        event.remove(engine, "before_cursor_execute", ouvir)
    assert escritas == []
    assert status_no_banco(db, cenario["vencida"]) == "pendente"
