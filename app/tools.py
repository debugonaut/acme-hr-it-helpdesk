"""Local LangChain tools: RAG policy search and ticket creation."""
from __future__ import annotations

import json
from typing import Any

from langchain_core.tools import BaseTool, tool

from app.config import Settings
from app.rag import PolicyStore
from app.tickets import TicketService


def build_policy_search_tool(settings: Settings, store: PolicyStore, embeddings: Any) -> BaseTool:
    @tool("search_policies")
    def search_policies(query: str) -> str:
        """Search the Acme Corp HR and IT policy documents and return the most relevant passages with sources.

        Use this for any policy question: leave, remote work, expenses, benefits, IT security,
        IT equipment, IT support, and onboarding.

        Args:
            query: A short search query with the key words of the policy question.
        """
        passages = store.search(
            query,
            embeddings=embeddings,
            k=settings.rag_top_k,
            min_similarity=settings.rag_min_similarity,
        )
        if not passages:
            return json.dumps({"passages": [], "note": "No matching policy section was found."})
        return json.dumps(
            {
                "passages": [
                    {
                        "source": p.source,
                        "title": p.title,
                        "section": p.section,
                        "similarity": round(p.similarity, 3),
                        "text": p.text,
                    }
                    for p in passages
                ]
            }
        )

    return search_policies


def build_create_ticket_tool(ticket_service: TicketService) -> BaseTool:
    @tool("create_ticket")
    def create_ticket(
        employee_code: str,
        category: str,
        subject: str,
        description: str = "",
        priority: str = "P3",
    ) -> str:
        """Create an HR or IT support ticket for an employee and return the new ticket ID.

        Use this when the employee asks to open, raise, log or create a ticket or report a problem
        that needs follow-up from HR or IT.

        Args:
            employee_code: Employee ID of the requester, for example E102.
            category: 'hr' for HR requests or 'it' for IT requests.
            subject: One-line summary of the request.
            description: Details of the problem or request.
            priority: One of P1, P2, P3, P4. Default P3. Use P1 for a company-wide outage, P2 when the employee is fully blocked, P4 for requests.
        """
        result = ticket_service.create_ticket(
            employee_code=employee_code,
            category=category,
            subject=subject,
            description=description,
            priority=priority,
        )
        return json.dumps(result)

    return create_ticket
