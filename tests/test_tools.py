import json

from app.config import Settings
from app.tools import build_create_ticket_tool, build_policy_search_tool


class FakeTicketService:
    def __init__(self):
        self.calls = []

    def create_ticket(self, employee_code, category, subject, description="", priority="P3"):
        self.calls.append(
            {
                "employee_code": employee_code,
                "category": category,
                "subject": subject,
                "description": description,
                "priority": priority,
            }
        )
        return {"ticket_id": "TKT-1004", "status": "open", "message": "Ticket TKT-1004 was created."}


class FakePassage:
    source = "expense_policy.md"
    title = "Expense Policy"
    section = "Meals During Business Travel"
    similarity = 0.81
    text = "## Meals During Business Travel\nUp to 75 USD per day."


class FakeStore:
    def __init__(self, passages):
        self.passages = passages
        self.queries = []

    def search(self, query, embeddings=None, k=4, min_similarity=0.25):
        self.queries.append(query)
        return self.passages


def test_create_ticket_tool_is_built_and_calls_service():
    service = FakeTicketService()
    ticket_tool = build_create_ticket_tool(service)
    assert ticket_tool is not None
    assert ticket_tool.name == "create_ticket"
    assert {"employee_code", "category", "subject", "description", "priority"} <= set(ticket_tool.args)

    result = json.loads(
        ticket_tool.invoke(
            {"employee_code": "E102", "category": "it", "subject": "VPN drops", "description": "Drops every 10 minutes"}
        )
    )
    assert result["ticket_id"] == "TKT-1004"
    assert service.calls == [
        {
            "employee_code": "E102",
            "category": "it",
            "subject": "VPN drops",
            "description": "Drops every 10 minutes",
            "priority": "P3",
        }
    ]


def test_policy_search_tool_returns_passages_with_sources():
    store = FakeStore([FakePassage()])
    settings = Settings(_env_file=None, openai_api_key="test")
    policy_tool = build_policy_search_tool(settings, store, embeddings=None)
    assert policy_tool.name == "search_policies"

    result = json.loads(policy_tool.invoke({"query": "meal limit travel"}))
    assert store.queries == ["meal limit travel"]
    assert result["passages"][0]["source"] == "expense_policy.md"
    assert result["passages"][0]["section"] == "Meals During Business Travel"


def test_policy_search_tool_handles_no_matches():
    store = FakeStore([])
    settings = Settings(_env_file=None, openai_api_key="test")
    policy_tool = build_policy_search_tool(settings, store, embeddings=None)
    result = json.loads(policy_tool.invoke({"query": "dress code"}))
    assert result["passages"] == []
    assert "No matching policy section" in result["note"]
