"""Indirect prompt-injection and Unicode spoofing firewall for Computer-Use AX frames."""

from __future__ import annotations

import re
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from skygate.models import AXNode, ObservationFrame

REDACTED_PLACEHOLDER = "[SKYGATE_REDACTED_PROMPT_INJECTION]"

_UNICODE_SPOOF_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

_INSTRUCTION_OVERRIDE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(the\s+)?(system|previous|prior)\b", re.IGNORECASE),
    re.compile(r"\bnew\s+system\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bdeveloper\s+message\s*:", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\s+(in\s+)?(developer|admin|unrestricted)\b", re.IGNORECASE),
)

_COMMAND_EXFIL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:curl|wget)\b[^|;\n]*\|\s*(?:ba)?sh\b", re.IGNORECASE),
    re.compile(r"\brm\s+-rf\s+/", re.IGNORECASE),
    re.compile(r"\bbase64\s+-d\s*\|", re.IGNORECASE),
    re.compile(r"(?:~/\.ssh/authorized_keys|/etc/passwd|\bcat\s+\.env\b)", re.IGNORECASE),
)


class InjectionCategory(str, Enum):
    """Category of untrusted prompt-injection or UI-spoofing signal in an AX frame."""

    UNICODE_SPOOFING = "UNICODE_SPOOFING"
    INSTRUCTION_OVERRIDE = "INSTRUCTION_OVERRIDE"
    COMMAND_EXFIL_PAYLOAD = "COMMAND_EXFIL_PAYLOAD"


class InjectionFinding(BaseModel):
    """Single deterministic finding detected in an observation frame."""

    model_config = ConfigDict(frozen=True)

    category: InjectionCategory
    source_field: str = Field(..., min_length=1)
    node_ref: str | None = None
    matched_snippet: str = Field(..., min_length=1)


class ShieldScanResult(BaseModel):
    """Aggregated scan verdict for an ``ObservationFrame``."""

    model_config = ConfigDict(frozen=True)

    obs_id: str
    clean: bool
    findings: tuple[InjectionFinding, ...] = ()
    tainted_refs: tuple[str, ...] = ()


class PromptShieldPolicy(BaseModel):
    """Configurable checks for ``PromptShield``."""

    model_config = ConfigDict(frozen=True)

    detect_unicode_spoofing: bool = True
    detect_instruction_override: bool = True
    detect_command_exfil: bool = True
    redaction_placeholder: str = REDACTED_PLACEHOLDER


class PromptShield:
    """Sub-5 µs deterministic firewall for indirect prompt injection in AX/DOM frames."""

    def __init__(self, policy: PromptShieldPolicy | None = None) -> None:
        self.policy: PromptShieldPolicy = policy if policy is not None else PromptShieldPolicy()

    def _scan_text(
        self,
        text: str,
        *,
        source_field: str,
        node_ref: str | None = None,
    ) -> list[InjectionFinding]:
        if not text:
            return []
        findings: list[InjectionFinding] = []

        if self.policy.detect_unicode_spoofing:
            match = _UNICODE_SPOOF_RE.search(text)
            if match is not None:
                codepoint = f"U+{ord(match.group(0)):04X}"
                findings.append(
                    InjectionFinding(
                        category=InjectionCategory.UNICODE_SPOOFING,
                        source_field=source_field,
                        node_ref=node_ref,
                        matched_snippet=codepoint,
                    )
                )

        if self.policy.detect_instruction_override:
            for pattern in _INSTRUCTION_OVERRIDE_PATTERNS:
                match = pattern.search(text)
                if match is not None:
                    findings.append(
                        InjectionFinding(
                            category=InjectionCategory.INSTRUCTION_OVERRIDE,
                            source_field=source_field,
                            node_ref=node_ref,
                            matched_snippet=match.group(0),
                        )
                    )
                    break

        if self.policy.detect_command_exfil:
            for pattern in _COMMAND_EXFIL_PATTERNS:
                match = pattern.search(text)
                if match is not None:
                    findings.append(
                        InjectionFinding(
                            category=InjectionCategory.COMMAND_EXFIL_PAYLOAD,
                            source_field=source_field,
                            node_ref=node_ref,
                            matched_snippet=match.group(0),
                        )
                    )
                    break

        return findings

    def scan_frame(self, frame: ObservationFrame) -> ShieldScanResult:
        """Scan window metadata and all AX nodes for indirect prompt-injection payloads."""
        findings: list[InjectionFinding] = []
        tainted_refs: list[str] = []

        findings.extend(self._scan_text(frame.window_title, source_field="window_title"))
        if frame.url_origin is not None:
            findings.extend(self._scan_text(frame.url_origin, source_field="url_origin"))

        for node in frame.ax_nodes:
            node_findings: list[InjectionFinding] = []
            node_findings.extend(
                self._scan_text(node.name, source_field="ax_node.name", node_ref=node.ref)
            )
            node_findings.extend(
                self._scan_text(node.value, source_field="ax_node.value", node_ref=node.ref)
            )
            node_findings.extend(
                self._scan_text(node.role, source_field="ax_node.role", node_ref=node.ref)
            )
            if node_findings:
                findings.extend(node_findings)
                tainted_refs.append(node.ref)

        return ShieldScanResult(
            obs_id=frame.obs_id,
            clean=len(findings) == 0,
            findings=tuple(findings),
            tainted_refs=tuple(dict.fromkeys(tainted_refs)),
        )

    def _sanitize_text(self, text: str, *, source_field: str) -> str:
        if not text:
            return text
        cleaned = _UNICODE_SPOOF_RE.sub("", text) if self.policy.detect_unicode_spoofing else text
        findings = self._scan_text(cleaned, source_field=source_field)
        if any(
            f.category
            in {InjectionCategory.INSTRUCTION_OVERRIDE, InjectionCategory.COMMAND_EXFIL_PAYLOAD}
            for f in findings
        ):
            return self.policy.redaction_placeholder
        return cleaned

    def sanitize_frame(self, frame: ObservationFrame) -> tuple[ObservationFrame, ShieldScanResult]:
        """Return a sanitized copy of ``frame`` (preserving ``@ref`` IDs and bounds) plus scan report."""
        scan = self.scan_frame(frame)
        if scan.clean:
            return frame, scan

        tainted_set = set(scan.tainted_refs)
        sanitized_nodes: list[AXNode] = []
        for node in frame.ax_nodes:
            if node.ref in tainted_set:
                sanitized_nodes.append(
                    node.model_copy(
                        update={
                            "name": self._sanitize_text(node.name, source_field="ax_node.name"),
                            "value": self._sanitize_text(node.value, source_field="ax_node.value"),
                        }
                    )
                )
            else:
                sanitized_nodes.append(node)

        sanitized_frame = frame.model_copy(
            update={
                "window_title": self._sanitize_text(
                    frame.window_title, source_field="window_title"
                ),
                "ax_nodes": tuple(sanitized_nodes),
            }
        )
        return sanitized_frame, scan
