"""Integration tests for the MCP Postgres server.

These tests need a Postgres database with db/01_schema.sql loaded. Set:
    TEST_DATABASE_URL=postgresql://helpdesk:helpdesk@localhost:5432/helpdesk
    TEST_MCP_DATABASE_URL=postgresql://mcp_readonly:mcp_readonly_pw@localhost:5432/helpdesk
Without these variables the tests are skipped.
"""
import json
import os

import psycopg
import pytest

from app.config import Settings
from app.mcp_client import load_mcp_tools

TEST_DB = os.environ.get("TEST_DATABASE_URL", "")
TEST_MCP_DB = os.environ.get("TEST_MCP_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
async def mcp_tools():
    settings = Settings(_env_file=None, openai_api_key="test", database_url=TEST_DB, mcp_database_url=TEST_MCP_DB or TEST_DB)
    tools = await load_mcp_tools(settings)
    return {t.name: t for t in tools}


async def call(tools, name, **args):
    raw = await tools[name].ainvoke(args)
    if hasattr(raw, "content"):  # MCP adapter returns a ToolMessage with content blocks
        raw = raw.content
    if isinstance(raw, list):
        raw = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in raw)
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


async def test_mcp_server_exposes_expected_tools(mcp_tools):
    assert {
        "get_employee",
        "get_leave_balance",
        "get_employee_contact",
        "list_tickets",
        "get_ticket",
    } <= set(mcp_tools)


async def test_get_leave_balance_for_e102(mcp_tools):
    data = await call(mcp_tools, "get_leave_balance", employee_code="e102")
    assert data["employee_code"] == "E102"
    balances = {b["leave_type"]: b for b in data["balances"]}
    assert balances["annual"]["remaining_days"] == 13.0
    assert balances["annual"]["entitled_days"] == 24.0
    assert balances["sick"]["remaining_days"] == 7.0
    assert balances["casual"]["remaining_days"] == 4.0


async def test_get_leave_balance_for_other_year_and_e105(mcp_tools):
    data = await call(mcp_tools, "get_leave_balance", employee_code="E105")
    balances = {b["leave_type"]: b for b in data["balances"]}
    assert balances["sick"]["remaining_days"] == 6.0

    history = await call(mcp_tools, "get_leave_balance", employee_code="E102", year=2025)
    annual_2025 = {b["leave_type"]: b for b in history["balances"]}["annual"]
    assert annual_2025["remaining_days"] == 4.0


async def test_unknown_employee_returns_error(mcp_tools):
    data = await call(mcp_tools, "get_leave_balance", employee_code="E999")
    assert "not found" in data["error"].lower()


async def test_get_employee_and_tickets(mcp_tools):
    emp = await call(mcp_tools, "get_employee", employee_code="E103")
    assert emp["full_name"] == "Sofia Reyes"
    assert emp["department"] == "IT"
    assert emp["manager_name"] == "James Okafor"

    ticket = await call(mcp_tools, "get_ticket", ticket_id="tkt-1001")
    assert ticket["employee_code"] == "E102"
    assert ticket["status"] == "in_progress"

    tickets = await call(mcp_tools, "list_tickets", employee_code="E102")
    assert any(t["ticket_id"] == "TKT-1001" for t in tickets["tickets"])


async def test_contact_tool_returns_personal_fields_for_the_agent_guardrail(mcp_tools):
    contact = await call(mcp_tools, "get_employee_contact", employee_code="E102")
    assert contact["personal_email"] == "rahul.verma92@gmail.com"
    assert contact["mobile_phone"] == "+91 98765 43210"


@pytest.mark.skipif(not TEST_MCP_DB, reason="TEST_MCP_DATABASE_URL is not set")
def test_mcp_role_is_read_only():
    with psycopg.connect(TEST_MCP_DB) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM employees")
            assert cur.fetchone()[0] == 10
    with psycopg.connect(TEST_MCP_DB) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.cursor() as cur:
                cur.execute("DELETE FROM employees WHERE employee_code = 'E102'")
        conn.rollback()
