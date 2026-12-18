"""Place a user-requested WhatsApp call through visible, verified screen control."""
from __future__ import annotations

import threading

from core import outcome


def call_whatsapp(parameters: dict, response=None, player=None, session_memory=None) -> str:
    params = parameters if isinstance(parameters, dict) else {}
    contact = " ".join(str(params.get("contact") or "").split())[:120]
    mode = str(params.get("mode") or "voice").strip().lower()
    if not contact:
        return outcome.failed("whatsapp_call", "name the WhatsApp contact to call")
    if mode not in {"voice", "video"}:
        return outcome.failed("whatsapp_call", "choose a voice or video call", to=contact)

    def work() -> None:
        try:
            from memory.config_manager import get_computer_control_enabled
            if not get_computer_control_enabled():
                _report(player, "Turn on Screen Control before asking Ryzen to place a WhatsApp call.")
                return
            from actions.open_app import open_app
            opened = open_app({"app_name": "WhatsApp"}, player=player)
            if opened.startswith(f"status={outcome.FAILED} "):
                _report(player, f"I couldn’t open WhatsApp: {opened}")
                return

            from plugins import screen_agent
            goal = (f"In WhatsApp, place a {mode} call to the contact named {contact!r}. "
                    "First verify the conversation header exactly matches this contact. "
                    "If there are similar contacts or the header is unclear, ask instead. "
                    "Do not click the call control until the user approves the on-screen "
                    "confirmation. Report whether the call screen visibly shows it is calling.")
            result = screen_agent.run({"action": "run", "goal": goal,
                                       "app_name": "WhatsApp"}, player=player)
            if not result.startswith("Screen task started:"):
                _report(player, result)
        except Exception as exc:
            _report(player, f"WhatsApp call could not start: {type(exc).__name__}: {exc}")

    try:
        threading.Thread(target=work, daemon=True, name="ryzen-whatsapp-call").start()
    except Exception as exc:
        return outcome.failed("whatsapp_call", f"could not start the call workflow: {type(exc).__name__}",
                              to=contact)
    return outcome.started("whatsapp_call", to=contact, mode=mode,
                           note="Ryzen will verify the contact and ask before dialing")


def _report(player, message: str) -> None:
    if player is None:
        print(f"[WhatsAppCall] {message}", flush=True)
        return
    try:
        player.write_log("SYS: " + message)
        say = getattr(player, "request_say", None)
        if callable(say):
            say("Tell the user this briefly and accurately in their language: " + message)
    except Exception as exc:
        print(f"[WhatsAppCall] report failed: {type(exc).__name__}", flush=True)


TOOL = {
    "name": "whatsapp_call",
    "description": (
        "Start a WhatsApp voice or video call to a named contact on the user's "
        "computer. Requires Screen Control. Open WhatsApp, verify the exact chat "
        "header, and stop if the contact is ambiguous. The screen agent must show "
        "an on-screen confirmation before clicking call. Never place a call from a "
        "general request to call someone without the contact being named."
    ),
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "contact": {"type": "STRING", "description": "Exact WhatsApp contact name to call"},
            "mode": {"type": "STRING", "enum": ["voice", "video"],
                     "description": "voice (default) or video"},
        },
        "required": ["contact"],
    },
    "handler": call_whatsapp,
}
