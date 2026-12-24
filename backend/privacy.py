from __future__ import annotations

import re
from typing import Any


ID_CARD_PATTERN = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
PHONE_PATTERN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
BANK_CARD_PATTERN = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
PASSWORD_PATTERN = re.compile(r"(?:密码|口令)\s*[:：是=]\s*\S+")


def detect_sensitive_info(text: str) -> list[dict[str, str]]:
    """Detect potentially sensitive personal data (FR-01 / BR-04 / FR-10)."""
    findings: list[dict[str, str]] = []
    if ID_CARD_PATTERN.search(text):
        findings.append({"type": "id_card", "label": "疑似身份证号"})
    if PHONE_PATTERN.search(text):
        findings.append({"type": "phone", "label": "疑似手机号"})
    if BANK_CARD_PATTERN.search(text):
        findings.append({"type": "bank_card", "label": "疑似银行卡号"})
    if PASSWORD_PATTERN.search(text):
        findings.append({"type": "password", "label": "疑似密码信息"})
    return findings


def mask_sensitive_text(text: str) -> str:
    """Redact personal identifiers before persisting to public community pools."""
    masked = ID_CARD_PATTERN.sub(lambda m: f"{m.group(0)[:4]}**********{m.group(0)[-4:]}", text)
    masked = PHONE_PATTERN.sub(lambda m: f"{m.group(0)[:3]}****{m.group(0)[-4:]}", masked)
    masked = BANK_CARD_PATTERN.sub(lambda m: f"{m.group(0)[:4]}********{m.group(0)[-4:]}", masked)
    masked = PASSWORD_PATTERN.sub("密码：[已脱敏]", masked)
    return masked


def privacy_summary(text: str) -> dict[str, Any]:
    findings = detect_sensitive_info(text)
    if not findings:
        return {"has_sensitive": False, "warnings": [], "masked_text": text}
    labels = "、".join(item["label"] for item in findings)
    return {
        "has_sensitive": True,
        "warnings": findings,
        "message": f"检测到{labels}。普通问答无需提供密码或完整证件号，系统已在公开池中自动脱敏。",
        "masked_text": mask_sensitive_text(text),
    }
