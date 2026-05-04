"""
agents/root_cause_analyzer.py
------------------------------
Agent 2 – Root Cause Analysis
Takes the log analysis summary and drills into the most probable root cause.
"""

from __future__ import annotations

import asyncio

from langchain.schema import HumanMessage, SystemMessage

from config.ai_client import get_llm


SYSTEM_PROMPT = """You are a senior infrastructure engineer performing Root Cause Analysis (RCA).
Given:
  • An incident description
  • A log analysis summary from a colleague

Your job is to determine the SINGLE most probable root cause.

Use the "5 Whys" methodology internally, but present only the conclusion.

Format your response as:
## Root Cause
<one clear sentence stating the root cause>

## Contributing Factors
<bullet list of 2-4 factors that contributed>

## Confidence
<HIGH / MEDIUM / LOW> – <one sentence justifying confidence level>

## Evidence
<the specific log lines or patterns that led to this conclusion>
"""


class RootCauseAnalyzerAgent:
    """Identifies the root cause of an incident from a log analysis."""

    def __init__(self):
        self.llm = get_llm(temperature=0.1)

    async def identify(
        self,
        incident_title: str,
        service_name: str,
        log_analysis: str,
    ) -> str:
        """
        Parameters
        ----------
        incident_title : str
        service_name   : str
        log_analysis   : str  – output from LogAnalyzerAgent

        Returns
        -------
        str – Markdown-formatted root cause analysis.
        """
        user_msg = (
            f"**Incident:** {incident_title}\n"
            f"**Service:** {service_name}\n\n"
            f"**Log Analysis from my colleague:**\n{log_analysis}\n\n"
            "Please perform root cause analysis."
        )

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ]

        response = await asyncio.wait_for(self.llm.ainvoke(messages), timeout=45)
        return response.content
