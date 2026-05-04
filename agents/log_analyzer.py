"""
agents/log_analyzer.py
----------------------
Agent 1 – Log Analysis
Reads raw log lines and produces a structured summary of what went wrong.
"""

from __future__ import annotations

import asyncio

from langchain.schema import HumanMessage, SystemMessage

from config.ai_client import get_llm


SYSTEM_PROMPT = """You are an expert Site Reliability Engineer specializing in log analysis.
Given a set of log entries from a service, your job is to:
1. Identify patterns, anomalies, and error sequences
2. Summarize what is happening in plain language
3. Highlight the most critical log lines
4. Note any correlated events or cascading failures

Be concise, technical, and actionable. Format your response as:
## Summary
<2-3 sentence overview>

## Key Anomalies
<bullet list of critical observations>

## Error Timeline
<chronological sequence of significant events>
"""


class LogAnalyzerAgent:
    """Analyzes a batch of log entries and returns a structured analysis."""

    def __init__(self):
        self.llm = get_llm(temperature=0.1)

    async def analyze(
        self,
        service_name: str,
        log_entries: list[dict],
    ) -> str:
        """
        Parameters
        ----------
        service_name : str
            Name of the service that generated the logs.
        log_entries : list[dict]
            Each dict has keys: level, message, timestamp.

        Returns
        -------
        str  – Markdown-formatted analysis.
        """
        if not log_entries:
            return "No log entries available for analysis."

        # Format logs for the prompt
        formatted_logs = "\n".join(
            f"[{e.get('timestamp', 'N/A')}] [{e.get('level', 'INFO')}] {e.get('message', '')}"
            for e in log_entries[-80:]   # cap at 80 lines to stay within context
        )

        user_msg = (
            f"Service: **{service_name}**\n\n"
            f"Log entries ({len(log_entries)} total, showing last 80):\n"
            f"```\n{formatted_logs}\n```\n\n"
            "Please analyze these logs."
        )

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ]

        response = await asyncio.wait_for(self.llm.ainvoke(messages), timeout=45)
        return response.content
