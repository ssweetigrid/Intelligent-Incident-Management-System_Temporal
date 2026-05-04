"""
agents/resolution_suggester.py
-------------------------------
Agent 3 – Resolution Suggester
Given log analysis + root cause, it suggests or plans a resolution.
Also decides whether the issue can be auto-resolved or needs human intervention.
"""

from __future__ import annotations

import asyncio

from langchain.schema import HumanMessage, SystemMessage

from config.ai_client import get_llm


SYSTEM_PROMPT = """You are an expert DevOps engineer responsible for incident resolution.
Given an incident, its log analysis, and the identified root cause, you must:

1. Propose a clear resolution plan
2. List immediate actions (what to do RIGHT NOW)
3. List preventive measures (stop this happening again)
4. Decide if this can be AUTO_RESOLVED (simple, safe, reversible action)
   or requires MANUAL_REQUIRED (complex, risky, needs human judgment)

Format your response as:
## Resolution Plan
<2-3 sentence overview of the fix>

## Immediate Actions
<numbered list of concrete steps>

## Preventive Measures
<bullet list of long-term fixes>

## Resolution Type
AUTO_RESOLVED or MANUAL_REQUIRED

## Reasoning
<why you chose AUTO_RESOLVED or MANUAL_REQUIRED>
"""

AUTO_RESOLVABLE_KEYWORDS = [
    "restart", "cache clear", "scale", "connection pool",
    "retry", "flush", "reload config", "rate limit",
]


class ResolutionSuggesterAgent:
    """Suggests a resolution and determines if it can be automated."""

    def __init__(self):
        self.llm = get_llm(temperature=0.3)

    async def suggest(
        self,
        incident_title: str,
        service_name: str,
        log_analysis: str,
        root_cause: str,
    ) -> tuple[str, str]:
        """
        Returns
        -------
        (resolution_text, resolution_status)
        resolution_status is one of: 'AUTO_RESOLVED', 'MANUAL_REQUIRED'
        """
        user_msg = (
            f"**Incident:** {incident_title}\n"
            f"**Service:** {service_name}\n\n"
            f"**Log Analysis:**\n{log_analysis}\n\n"
            f"**Root Cause:**\n{root_cause}\n\n"
            "Please suggest a resolution."
        )

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ]

        response = await asyncio.wait_for(self.llm.ainvoke(messages), timeout=45)
        resolution_text = response.content

        # Extract resolution type from the response
        resolution_status = self._extract_resolution_type(resolution_text)

        return resolution_text, resolution_status

    @staticmethod
    def _extract_resolution_type(text: str) -> str:
        """Parse AUTO_RESOLVED / MANUAL_REQUIRED from agent output."""
        upper = text.upper()
        if "AUTO_RESOLVED" in upper:
            return "AUTO_RESOLVED"
        if "MANUAL_REQUIRED" in upper:
            return "MANUAL_REQUIRED"
        # Fallback heuristic
        for kw in AUTO_RESOLVABLE_KEYWORDS:
            if kw in text.lower():
                return "AUTO_RESOLVED"
        return "MANUAL_REQUIRED"
