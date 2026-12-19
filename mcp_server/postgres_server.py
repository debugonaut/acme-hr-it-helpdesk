"""MCP server that exposes read-only HR database tools over Postgres.

Run as a stdio MCP server:

    DATABASE_URL=postgresql://mcp_readonly:...@localhost:5432/helpdesk \
        python -m mcp_server.postgres_server

The agent connects to this server with the MCP protocol. Every tool runs inside a
READ ONLY transaction, and the connection should use a SELECT-only database role
(see db/02_roles.sh) for defense in depth.
"""
from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row

try:  # MCP Python SDK >= 1.2
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover - older SDK layout
    from mcp.server.fastmcp.server import FastMCP  # type: ignore

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk")

mcp = FastMCP(
    "acme-hr-postgres",
    instructions=(
        "Read-only access to the Acme Corp HR database. Use these tools for employee-specific "
        "questions such as leave balances, employee profiles and support tickets."
    ),
)


def _connect() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL, connect_timeout=5, row_factory=dict_row)


def _fetch_all(sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    with _connect() as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]


def _fetch_one(sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
    rows = _fetch_all(sql, params)
    return rows[0] if rows else None


def _clean_code(employee_code: str) -> str:
    return (employee_code or "").strip().upper()


def _json(payload: Any) -> str:
    return json.dumps(payload, default=str)


@mcp.tool()
def get_employee(employee_code: str) -> str:
    """Get an employee's work profile: name, department, job title, manager, work email, location and start date.

    Args:
        employee_code: The employee ID, for example E102.
    """
    code = _clean_code(employee_code)
    row = _fetch_one(
        """
        SELECT e.employee_code, e.full_name, e.department, e.job_title, e.manager_code,
               m.full_name AS manager_name, e.work_email, e.location, e.employment_type,
               e.start_date, e.status
        FROM employees e
        LEFT JOIN employees m ON m.employee_code = e.manager_code
        WHERE e.employee_code = %s
        """,
        (code,),
    )
    if not row:
        return _json({"error": f"Employee {code} was not found."})
    return _json(row)


@mcp.tool()
def get_leave_balance(employee_code: str, year: int | None = None) -> str:
    """Get an employee's leave balance: entitled, used and remaining days for annual, sick and casual leave.

    Args:
        employee_code: The employee ID, for example E102.
        year: Calendar year. Defaults to the current year.
    """
    code = _clean_code(employee_code)
    target_year = int(year) if year else date.today().year
    employee = _fetch_one("SELECT full_name FROM employees WHERE employee_code = %s", (code,))
    if not employee:
        return _json({"error": f"Employee {code} was not found."})
    rows = _fetch_all(
        """
        SELECT leave_type, entitled_days, used_days,
               (entitled_days - used_days) AS remaining_days
        FROM leave_balances
        WHERE employee_code = %s AND year = %s
        ORDER BY CASE leave_type WHEN 'annual' THEN 1 WHEN 'sick' THEN 2 ELSE 3 END
        """,
        (code, target_year),
    )
    if not rows:
        return _json({"employee_code": code, "employee_name": employee["full_name"], "year": target_year, "balances": [],
                      "note": f"No leave records for {target_year}."})
    balances = [
        {
            "leave_type": r["leave_type"],
            "entitled_days": float(r["entitled_days"]),
            "used_days": float(r["used_days"]),
            "remaining_days": float(r["remaining_days"]),
        }
        for r in rows
    ]
    return _json({"employee_code": code, "employee_name": employee["full_name"], "year": target_year, "balances": balances})


@mcp.tool()
def get_employee_contact(employee_code: str) -> str:
    """Get an employee's personal contact details (personal email, mobile phone, home address).

    These fields are personal data. The helpdesk agent masks them before showing an answer.

    Args:
        employee_code: The employee ID, for example E102.
    """
    code = _clean_code(employee_code)
    row = _fetch_one(
        "SELECT employee_code, full_name, personal_email, mobile_phone, home_address FROM employees WHERE employee_code = %s",
        (code,),
    )
    if not row:
        return _json({"error": f"Employee {code} was not found."})
    return _json(row)


@mcp.tool()
def list_tickets(employee_code: str, status: str | None = None) -> str:
    """List support tickets that belong to an employee, newest first.

    Args:
        employee_code: The employee ID, for example E102.
        status: Optional filter: open, in_progress, resolved or closed.
    """
    code = _clean_code(employee_code)
    employee = _fetch_one("SELECT full_name FROM employees WHERE employee_code = %s", (code,))
    if not employee:
        return _json({"error": f"Employee {code} was not found."})
    sql = ("SELECT ticket_id, employee_code, category, subject, description, priority, status, provider, created_at "
           "FROM tickets WHERE employee_code = %s")
    params: list[Any] = [code]
    if status:
        sql += " AND status = %s"
        params.append(status.strip().lower())
    sql += " ORDER BY created_at DESC, ticket_id DESC LIMIT 20"
    rows = _fetch_all(sql, tuple(params))
    return _json({"employee_code": code, "employee_name": employee["full_name"], "tickets": rows})


@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """Get one support ticket by its ticket ID, for example TKT-1001.

    Args:
        ticket_id: The ticket ID, for example TKT-1001.
    """
    tid = (ticket_id or "").strip().upper()
    row = _fetch_one(
        "SELECT ticket_id, employee_code, category, subject, description, priority, status, provider, created_at "
        "FROM tickets WHERE ticket_id = %s",
        (tid,),
    )
    if not row:
        return _json({"error": f"Ticket {tid} was not found."})
    return _json(row)


if __name__ == "__main__":
    mcp.run()
