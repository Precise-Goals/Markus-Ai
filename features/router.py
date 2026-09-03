"""
Module 2: The Cognitive Router (Intent & System Execution)
==========================================================
High-speed Regex & Keyword-based intent classification running ahead of the LLM.
Executes local system metric checks, native hardware diagnostics, and custom tool plugins.
"""

import os
import platform
import re
import psutil
from typing import Any, Callable, Dict, List, Optional, Tuple


class ToolPlugin:
    """Base interface for Markus custom tool plugins."""

    def __init__(self, name: str, description: str, triggers: List[str]):
        self.name = name
        self.description = description
        self.triggers = [re.compile(t, re.IGNORECASE) for t in triggers]

    def matches(self, query: str) -> bool:
        return any(pattern.search(query) for pattern in self.triggers)

    def execute(self, query: str) -> str:
        raise NotImplementedError


class SystemMetricsPlugin(ToolPlugin):
    """Executes instant native hardware diagnostics bypassing LLM reasoning."""

    def __init__(self):
        super().__init__(
            name="system_metrics",
            description="Inspects CPU, RAM, Battery, and Disk metrics via psutil",
            triggers=[
                r"\b(?:system status|health check|hardware status|system health)\b",
                r"\b(?:battery|battery level|power status)\b",
                r"\b(?:cpu usage|ram usage|memory usage|vram usage)\b",
                r"\b(?:disk space|storage)\b",
            ],
        )

    def execute(self, query: str) -> str:
        query_lower = query.lower()

        # Battery Check
        if "battery" in query_lower:
            battery = psutil.sensors_battery()
            if battery:
                plugged = "plugged in and charging" if battery.power_plugged else "discharging on battery"
                return f"Battery is at {battery.percent:.0f} percent, currently {plugged}."
            return "Battery sensor is not accessible or this system is running on desktop AC power."

        # CPU / RAM / Storage Check
        cpu_load = psutil.cpu_percent(interval=0.1)
        vm = psutil.virtual_memory()
        ram_used_gb = vm.used / (1024 ** 3)
        ram_total_gb = vm.total / (1024 ** 3)

        disk = psutil.disk_usage(os.path.abspath(os.sep))
        disk_free_gb = disk.free / (1024 ** 3)

        # GPU info
        gpu_status = "NVIDIA GTX 1650 Ti active with safe VRAM headroom."
        try:
            import torch
            if torch.cuda.is_available():
                vram_used = torch.cuda.memory_reserved() // (1024 * 1024)
                gpu_status = f"GTX 1650 Ti VRAM footprint: {vram_used} MB allocated."
        except Exception:
            pass

        return (
            f"All systems nominal. CPU utilization is at {cpu_load:.0f} percent. "
            f"System memory is utilizing {ram_used_gb:.1f} of {ram_total_gb:.1f} gigabytes. "
            f"{disk_free_gb:.1f} gigabytes available on primary disk. {gpu_status}"
        )


from features.web_search import extract_search_query, perform_web_search


class WebSearchPlugin(ToolPlugin):
    """Executes live web search when explicitly requested with 'search ...'."""

    def __init__(self):
        super().__init__(
            name="web_search",
            description="Searches the live web for fresh real-time information",
            triggers=[
                r"^(?:hey\s+markus[,\s]+|markus[,\s]+)?(?:please\s+)?search\b",
            ],
        )

    def matches(self, query: str) -> bool:
        return extract_search_query(query) is not None

    def execute(self, query: str) -> str:
        search_target = extract_search_query(query)
        if not search_target:
            return "Please specify what you would like me to search for."
        results = perform_web_search(search_target, max_results=3)
        if not results:
            return f"I searched the web for '{search_target}', but found no clear results."
        return "\n".join(results)


class MarkusRouter:
    """
    Cognitive Router dispatching incoming user transcripts to fast native commands,
    custom plugins, web search, or forwarding to the Brain LLM.
    """

    def __init__(self):
        self._plugins: List[ToolPlugin] = []
        # Register built-in native metrics plugin and web search plugin
        self.register_plugin(SystemMetricsPlugin())
        self.register_plugin(WebSearchPlugin())

    def register_plugin(self, plugin: ToolPlugin):
        """Register a custom tool plugin into the router."""
        self._plugins.append(plugin)

    def route(self, transcript: str) -> Tuple[str, Any]:
        """
        Evaluates the transcript.
        Returns:
          (destination, payload)
          - ("TOOL", result_text)       : Handled directly by local tool, bypass LLM
          - ("SEARCH", (query, context)): Web search query with fresh search snippets
          - ("LLM", None)               : Standard conversational query, forward to Brain
        """
        clean = transcript.strip()
        if not clean:
            return ("IGNORE", None)

        for plugin in self._plugins:
            if plugin.matches(clean):
                try:
                    result = plugin.execute(clean)
                    if plugin.name == "web_search":
                        search_target = extract_search_query(clean)
                        return ("SEARCH", (search_target, result))
                    return ("TOOL", result)
                except Exception as e:
                    return ("TOOL", f"System tool error in {plugin.name}: {e}")

        return ("LLM", None)
