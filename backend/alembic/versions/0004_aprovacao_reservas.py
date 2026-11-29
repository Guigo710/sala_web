"""Reservas com aprovação do admin (ADR-0011, contrato 1.5 §2).

`ativa` vira `aprovada`; status novos `pendente`, `recusada`, `expirada`; colunas da decisão do admin; a restrição de
exclusão passa a valer para `pendente` e `aprovada`; índice parcial da fila. Tudo numa transação (o Alembic roda cada
migration dentro de uma no PostgreSQL).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS_NOVOS = "CHECK (status IN ('pendente','aprovada','recusada','expirada','cancelada'))"
CANCELAMENTO_NOVO = """CHECK (
    (status <> 'cancelada' AND cancelada_em IS NULL AND cancelada_por_id IS NULL)
 OR (status =  'cancelada' AND cancelada_em IS NOT NULL AND cancelada_por_id IS NOT NULL)
)"""
DECISAO = """CHECK (
    (status IN ('pendente','expirada') AND decidida_em IS NULL AND decidida_por_id IS NULL AND motivo_recusa IS NULL)
 OR (status = 'recusada' AND decidida_em IS NOT NULL AND decidida_por_id IS NOT NULL)
 OR (status IN ('aprovada','cancelada') AND motivo_recusa IS NULL
     AND (decidida_em IS NULL) = (decidida_por_id IS NULL))
)"""
EXCLUSAO_NOVA = (
    "EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status IN ('pendente','aprovada'))"
)

STATUS_ANTIGOS = "CHECK (status IN ('ativa','cancelada'))"
CANCELAMENTO_ANTIGO = """CHECK (
    (status = 'ativa'     AND cancelada_em IS NULL AND cancelada_por_id IS NULL)
 OR (status = 'cancelada' AND cancelada_em IS NOT NULL AND cancelada_por_id IS NOT NULL)
)"""
EXCLUSAO_ANTIGA = "EXCLUDE USING gist (sala_id WITH =, periodo WITH &&) WHERE (status = 'ativa')"


def upgrade() -> None:
    op.execute("ALTER TABLE reservas DROP CONSTRAINT ex_reservas_sem_sobreposicao")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT reservas_status_check")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT ck_reservas_cancelamento")
    op.execute("ALTER TABLE reservas ADD COLUMN decidida_em timestamptz")
    op.execute(
        "ALTER TABLE reservas ADD COLUMN decidida_por_id integer REFERENCES professores(id) ON DELETE RESTRICT"
    )
    op.execute("ALTER TABLE reservas ADD COLUMN motivo_recusa varchar(200)")
    # Reservas existentes viram aprovadas, sem decisão registrada (ninguém decidiu).
    op.execute("UPDATE reservas SET status = 'aprovada' WHERE status = 'ativa'")
    op.execute("ALTER TABLE reservas ALTER COLUMN status SET DEFAULT 'pendente'")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT reservas_status_check {STATUS_NOVOS}")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT ck_reservas_cancelamento {CANCELAMENTO_NOVO}")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT ck_reservas_decisao {DECISAO}")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT ex_reservas_sem_sobreposicao {EXCLUSAO_NOVA}")
    op.execute("CREATE INDEX ix_reservas_pendentes ON reservas (data, inicio) WHERE status = 'pendente'")


def downgrade() -> None:
    # Volta ao esquema 0003, perdendo informação (aceito, contrato §2): pendente/aprovada → ativa;
    # recusada/expirada → cancelada, com os dados da decisão (ou de quem criou) no cancelamento.
    op.execute("DROP INDEX ix_reservas_pendentes")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT ex_reservas_sem_sobreposicao")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT ck_reservas_decisao")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT ck_reservas_cancelamento")
    op.execute("ALTER TABLE reservas DROP CONSTRAINT reservas_status_check")
    op.execute("UPDATE reservas SET status = 'ativa' WHERE status IN ('pendente','aprovada')")
    op.execute(
        "UPDATE reservas SET status = 'cancelada',"
        " cancelada_em = coalesce(decidida_em, now()),"
        " cancelada_por_id = coalesce(decidida_por_id, criado_por_id),"
        " motivo_cancelamento = coalesce(motivo_recusa, motivo_cancelamento)"
        " WHERE status IN ('recusada','expirada')"
    )
    op.execute("ALTER TABLE reservas ALTER COLUMN status SET DEFAULT 'ativa'")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT reservas_status_check {STATUS_ANTIGOS}")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT ck_reservas_cancelamento {CANCELAMENTO_ANTIGO}")
    op.execute(f"ALTER TABLE reservas ADD CONSTRAINT ex_reservas_sem_sobreposicao {EXCLUSAO_ANTIGA}")
    op.execute("ALTER TABLE reservas DROP COLUMN motivo_recusa")
    op.execute("ALTER TABLE reservas DROP COLUMN decidida_por_id")
    op.execute("ALTER TABLE reservas DROP COLUMN decidida_em")
