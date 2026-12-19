"""Ticket creation: mock provider (Postgres `tickets` table) or monday.com."""
from __future__ import annotations

import logging
from typing import Any

import httpx
import psycopg
from psycopg.rows import dict_row

from app.config import Settings

logger = logging.getLogger(__name__)

VALID_CATEGORIES = {"hr", "it"}
VALID_PRIORITIES = {"P1", "P2", "P3", "P4"}
MONDAY_API_URL = "https://api.monday.com/v2"


class TicketService:
    def __init__(self, settings: Settings):
        self.settings = settings

    def create_ticket(
        self,
        employee_code: str,
        category: str,
        subject: str,
        description: str = "",
        priority: str = "P3",
    ) -> dict[str, Any]:
        code = (employee_code or "").strip().upper()
        category = (category or "it").strip().lower()
        priority = (priority or "P3").strip().upper()
        subject = (subject or "").strip()
        description = (description or "").strip()

        if not code:
            return {"error": "employee_code is required."}
        if category not in VALID_CATEGORIES:
            return {"error": "category must be 'hr' or 'it'."}
        if priority not in VALID_PRIORITIES:
            return {"error": "priority must be one of P1, P2, P3, P4."}
        if not subject:
            return {"error": "subject is required."}

        if self.settings.ticket_provider.lower() == "monday" and self.settings.monday_api_key:
            return self._create_in_monday(code, category, subject, description, priority)
        return self._create_mock(code, category, subject, description, priority)

    # -- mock provider -----------------------------------------------------
    def _create_mock(self, code: str, category: str, subject: str, description: str, priority: str) -> dict[str, Any]:
        try:
            with psycopg.connect(self.settings.database_url, connect_timeout=5, row_factory=dict_row) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT full_name FROM employees WHERE employee_code = %s", (code,))
                    if not cur.fetchone():
                        return {"error": f"Employee {code} was not found. A ticket needs a valid employee code."}
                    cur.execute(
                        """
                        INSERT INTO tickets (employee_code, category, subject, description, priority, provider)
                        VALUES (%s, %s, %s, %s, %s, 'mock')
                        RETURNING ticket_id, employee_code, category, subject, description, priority, status, created_at
                        """,
                        (code, category, subject, description, priority),
                    )
                    row = dict(cur.fetchone())
                conn.commit()
        except psycopg.Error as exc:
            logger.exception("Mock ticket creation failed")
            return {"error": f"Could not create the ticket: {exc.__class__.__name__}"}
        row["created_at"] = row["created_at"].isoformat() if row.get("created_at") else None
        row["provider"] = "mock"
        row["message"] = f"Ticket {row['ticket_id']} was created."
        return row

    # -- monday.com provider ----------------------------------------------
    def _create_in_monday(self, code: str, category: str, subject: str, description: str, priority: str) -> dict[str, Any]:
        s = self.settings
        if not s.monday_board_id:
            return {"error": "MONDAY_BOARD_ID is not configured."}

        column_values: dict[str, Any] = {}
        if s.monday_category_column_id:
            column_values[s.monday_category_column_id] = {"label": "HR" if category == "hr" else "IT"}
        if s.monday_priority_column_id:
            column_values[s.monday_priority_column_id] = {"label": priority}
        if s.monday_description_column_id:
            column_values[s.monday_description_column_id] = f"Employee: {code}\n\n{description}"

        query = """
        mutation CreateTicket($board_id: ID!, $item_name: String!, $column_values: JSON!) {
          create_item(board_id: $board_id, item_name: $item_name, column_values: $column_values) {
            id
            url
          }
        }
        """
        variables = {"board_id": s.monday_board_id, "item_name": f"[{priority}] {subject}", "column_values": column_values}
        try:
            response = httpx.post(
                MONDAY_API_URL,
                json={"query": query, "variables": variables},
                headers={"Authorization": s.monday_api_key, "Content-Type": "application/json", "API-Version": "2024-10"},
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("errors"):
                return {"error": f"monday.com returned an error: {payload['errors'][0].get('message', 'unknown error')}"}
            item = (payload.get("data") or {}).get("create_item") or {}
        except (httpx.HTTPError, ValueError) as exc:
            logger.exception("monday.com ticket creation failed")
            return {"error": f"Could not create the ticket in monday.com: {exc.__class__.__name__}"}

        return {
            "ticket_id": f"MON-{item.get('id')}",
            "provider": "monday",
            "external_id": item.get("id"),
            "url": item.get("url"),
            "employee_code": code,
            "category": category,
            "subject": subject,
            "description": description,
            "priority": priority,
            "status": "open",
            "message": f"Ticket MON-{item.get('id')} was created in monday.com.",
        }
