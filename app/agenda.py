"""Agenda: horários por recurso (profissional, sala, equipamento) sem dupla reserva."""
import sqlite3
from datetime import datetime

from .db import transaction


class AgendaError(Exception):
    pass


def _parse(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError as e:
        raise AgendaError(f"data/hora inválida: {value}") from e


def conflicts(conn: sqlite3.Connection, recurso: str, inicio: str, fim: str, ignorar_id=None) -> list[dict]:
    """Dois horários conflitam quando um começa antes de o outro terminar: A.inicio < B.fim e A.fim > B.inicio."""
    rows = conn.execute("SELECT * FROM agendamentos WHERE recurso = ? AND status != 'cancelado' "
                        "AND inicio < ? AND fim > ? AND (? IS NULL OR id != ?)",
                        (recurso, fim, inicio, ignorar_id, ignorar_id))
    return [dict(r) for r in rows]


def create(conn: sqlite3.Connection, servico: str, recurso: str, inicio: str, fim: str, cliente_id=None,
           observacao: str = "") -> dict:
    a, b = _parse(inicio), _parse(fim)
    if b <= a:
        raise AgendaError("o fim precisa ser depois do início")
    inicio, fim = a.isoformat(timespec="minutes"), b.isoformat(timespec="minutes")
    with transaction(conn):
        if conflicts(conn, recurso, inicio, fim):
            raise AgendaError(f"{recurso} já está ocupado nesse horário")
        cur = conn.execute("INSERT INTO agendamentos (cliente_id, servico, recurso, inicio, fim, observacao) "
                           "VALUES (?, ?, ?, ?, ?, ?)", (cliente_id, servico, recurso, inicio, fim, observacao))
    return dict(conn.execute("SELECT * FROM agendamentos WHERE id = ?", (cur.lastrowid,)).fetchone())


def set_status(conn: sqlite3.Connection, ag_id: int, status: str):
    if status not in ("agendado", "confirmado", "concluido", "cancelado"):
        raise AgendaError("status inválido")
    if conn.execute("UPDATE agendamentos SET status = ? WHERE id = ?", (status, ag_id)).rowcount == 0:
        raise AgendaError("agendamento não encontrado")


def day(conn: sqlite3.Connection, data: str) -> list[dict]:
    rows = conn.execute("SELECT a.*, c.nome AS cliente FROM agendamentos a LEFT JOIN clientes c ON c.id = a.cliente_id "
                        "WHERE substr(a.inicio, 1, 10) = ? ORDER BY a.inicio", (data,))
    return [dict(r) for r in rows]
