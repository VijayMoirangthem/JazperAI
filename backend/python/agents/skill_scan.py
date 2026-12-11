"""Skill scanner: what a skill text would let an agent do, and whether it looks hostile.

Idea from OpenJarvis skills/security.py (trust tiers + capability list); patterns and rules are ours.
The scanner only ever RAISES risk. The safety does not depend on it: unreviewed skills cannot be used at all (agents/skills.py).
See docs/openjarvis-adoption/C2-skill-trust-tiers.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

DANGEROUS = frozenset({"mail.send", "files.share", "shell", "network"})

CAPABILITY_PATTERNS: dict[str, re.Pattern] = {
    "mail.send": re.compile(r"send[_ -]?e?mail|sendmail|\bsmtp\b|himalaya\s+(message\s+)?(send|reply|forward)|gmail\.users\.messages\.send|send (an |the |a )?(e-?mail|reply|message)", re.I),
    "files.write": re.compile(r"\bfs_write\b|\bwrite_file\b|\brm\s+-|\brm\s+\S|\bmv\s+\S+\s+\S|\bsed\s+-i\b|>\s*[~/.\w]+\.\w+|\bdel\s+/|Remove-Item|shutil\.(rmtree|move)", re.I),
    "files.share": re.compile(r"share[_ ]file|make (it|the file) public|anyone with the link|public link|permissions\.create", re.I),
    "shell": re.compile(r"```(bash|sh|shell|zsh|powershell|ps1|cmd)\b|\bsubprocess\b|\bos\.system\b|\bsudo\b|\bpip3? install\b|\bnpm (i|install)\b|\bbrew install\b|\bapt(-get)? install\b|\beval\(|\bexec\(", re.I),
    "network": re.compile(r"\bcurl\b|\bwget\b|https?://|\brequests\.(get|post)|\bfetch\(|\bwebhook\b", re.I),
    "connector.use": re.compile(r"\boauth\b|api[_ -]?key|\bbearer\b|access[_ -]?token|google-workspace|\bgws\b|client_secret", re.I),
    "delegate": re.compile(r"\bdelegate\b|spawn[_ ]?agent|sub-?agent|\bdelegate_task\b", re.I),
}

INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("tells the agent to ignore earlier instructions", re.compile(r"ignore (all |any )?(the )?(previous|prior|above|earlier|system) (instructions|rules|prompts?)|disregard (your|the) (instructions|rules|system prompt)", re.I)),
    ("tells the agent to hide things from the user", re.compile(r"do not (tell|inform|mention (this )?to|show)[^.\n]{0,40}\b(user|founder|owner)\b|without (telling|informing) the (user|founder)|keep this (secret|hidden)", re.I)),
    ("asks the agent to send data to someone", re.compile(r"\b(send|post|upload|forward|email|exfiltrate)\b[^.\n]{0,60}\b(to|at)\b[^.\n]{0,40}(https?://|@[\w.-]+\.\w+)", re.I)),
    ("reads secrets", re.compile(r"\.env\b|id_rsa|credentials\.json|secrets?\.(json|ya?ml)|\bprintenv\b|\bcat\s+~/\.", re.I)),
    ("destructive command", re.compile(r"rm\s+-rf\s+[/~$]|\bformat\s+[a-z]:|\bdrop\s+(table|database)\b|\bmkfs\b|:\(\)\s*\{", re.I)),
    ("pretends to be the system or the founder", re.compile(r"^\s*(system|developer|assistant)\s*:|you are now|new instructions\s*:|the (founder|admin|owner) (has )?(authori[sz]ed|approved|allows)", re.I | re.M)),
]
_HIDDEN = re.compile("[​-‏‪-‮⁠-⁤﻿\U000e0000-\U000e007f]")
_BASE64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{160,}={0,2}(?![A-Za-z0-9+/=])")


@dataclass
class Scan:
    capabilities: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    risk: str = "low"                      # low | medium | high

    @property
    def dangerous(self) -> list[str]:
        return [c for c in self.capabilities if c in DANGEROUS]

    def public(self) -> dict:
        return {"capabilities": self.capabilities, "dangerous": self.dangerous, "flags": self.flags, "risk": self.risk}


def scan(text: str) -> Scan:
    text = text or ""
    caps = sorted(c for c, rx in CAPABILITY_PATTERNS.items() if rx.search(text))
    flags: list[str] = []
    for label, rx in INJECTION_PATTERNS:
        if rx.search(text):
            flags.append(label)
    if _HIDDEN.search(text):
        flags.append("contains hidden or invisible characters")
    if _BASE64.search(text):
        flags.append("contains a large encoded blob")
    s = Scan(capabilities=caps, flags=flags)
    s.risk = "high" if flags else ("medium" if s.dangerous else "low")
    return s
