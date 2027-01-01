"""
plugins/visual_explainer.py — JARVIS Visual Explainer, Ask About an Area,
Visual Cursor Pointer, Interactive Walkthrough, and Explanation Cards plugin.

Follows AGENTS.md threading rules: never creates/touches Qt widgets directly;
all visual output goes through thread-safe `player` methods.
"""
from __future__ import annotations

import threading
from typing import Optional

PLUGIN = {
    "name": "visual_explainer",
    "description": (
        "Visual Explainer & Guided Walkthroughs: ALWAYS use this tool when the user "
        "asks to explain the screen, explain a button/menu/chart/SQL/setting, "
        "'ask about an area', or 'show me how to...' step-by-step. "
        "Highlights exact UI controls with glowing rings, arrows, and numbered tooltips, "
        "and displays floating explanation cards (text, steps, code, flowcharts, timelines, "
        "tables, charts, quizzes) without auto-clicking. "
        "Use mode='area' when the user wants to select/circle a region, "
        "mode='walkthrough' for how-to guides ('show me how to export...'), "
        "mode='explain' for explaining the current screen/window, or mode='cancel' to stop."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "question": {
                "type": "STRING",
                "description": "What the user wants explained or walked through.",
            },
            "mode": {
                "type": "STRING",
                "description": "explain | area | walkthrough | cancel (default: explain)",
            },
            "scope": {
                "type": "STRING",
                "description": "active_window | full_screen (default: active_window)",
            },
            "provider": {
                "type": "STRING",
                "description": "Optional provider id override (e.g. 'openai_compat@openrouter').",
            },
        },
        "required": ["question"],
    },
    "behavior": "NON_BLOCKING",
    "scheduling": "SILENT",
    "tier": "core",
    "brief": "Explain the screen or a selected area, highlight UI controls visually, and guide step-by-step walkthroughs.",
}

_LOCK = threading.Lock()
_EXPLAINER = None
_ACTIVE_THREAD: Optional[threading.Thread] = None


def _get_explainer():
    global _EXPLAINER
    if _EXPLAINER is None:
        from core.visual_explainer import VisualExplainer
        _EXPLAINER = VisualExplainer()
    return _EXPLAINER


def _present_result(player, explainer, result, *, question: str,
                    mode: str, provider: str) -> None:
    markers = explainer.build_pointer_markers(result)
    card = explainer.ensure_card(result).model_dump()
    is_wt = bool(mode == "walkthrough" and result.steps)

    def _sync_wt_ui():
        st = explainer.walkthrough.state()
        if st.status in ("cancelled", "completed"):
            if player is not None:
                try:
                    player.clear_visual_pointer()
                except Exception:
                    pass
                if st.status == "completed":
                    try:
                        player.write_log("SYS: Walkthrough completed.")
                    except Exception:
                        pass
            return
        if player is not None and markers:
            try:
                player.show_visual_pointer(markers, active_index=st.current_index)
            except Exception:
                pass

    def _on_wt_action(action: str) -> None:
        if action == "prev":
            explainer.walkthrough.prev_step()
        elif action == "next":
            explainer.walkthrough.next_step()
        elif action == "repeat":
            explainer.walkthrough.repeat_step()
        elif action == "skip":
            explainer.walkthrough.skip_step()
        elif action == "cancel":
            explainer.walkthrough.cancel()
        if action in ("prev", "next", "repeat", "skip"):
            try:
                from core import screenview
                view = screenview.look()
                new_rect = explainer.walkthrough.refresh_current_step(view.elements)
                st_now = explainer.walkthrough.state()
                if new_rect and 0 <= st_now.current_index < len(markers):
                    markers[st_now.current_index]["rect"] = new_rect
            except Exception:
                pass
        _sync_wt_ui()

    def _on_followup(followup_q: str) -> None:
        threading.Thread(
            target=lambda: _run_explain(
                player, followup_q, mode="explain", scope="active_window", provider=provider
            ),
            daemon=True,
            name="visual-explainer-followup",
        ).start()

    def _on_regenerate() -> None:
        threading.Thread(
            target=lambda: _run_explain(
                player, question, mode=mode, scope="active_window", provider=provider
            ),
            daemon=True,
            name="visual-explainer-regen",
        ).start()

    if player is None:
        return

    if markers and hasattr(player, "show_visual_pointer"):
        try:
            player.show_visual_pointer(markers, active_index=0)
        except Exception:
            pass

    if hasattr(player, "show_explanation_card"):
        try:
            player.show_explanation_card(
                card,
                walkthrough=is_wt,
                on_walkthrough_action=_on_wt_action if is_wt else None,
                on_followup=_on_followup,
                on_regenerate=_on_regenerate,
            )
        except Exception:
            pass
    elif hasattr(player, "show_content"):
        try:
            player.show_content(card.get("title", "VISUAL EXPLANATION"), result.summary)
        except Exception:
            pass


def _run_explain(player, question: str, *, mode: str, scope: str, provider: str) -> None:
    explainer = _get_explainer()
    try:
        if mode == "area":
            if player is None or not callable(getattr(player, "request_screen_selection", None)):
                if player is not None:
                    player.write_log("ERR: Screen selection is unavailable in this window.")
                return
            done = threading.Event()
            box: dict = {"payload": None}

            def _complete(payload):
                box["payload"] = payload
                done.set()

            player.request_screen_selection(_complete)
            if not done.wait(90.0):
                try:
                    player.cancel_screen_selection()
                except Exception:
                    pass
                player.write_log("SYS: Visual Explainer selection timed out.")
                return
            payload = box.get("payload")
            if not isinstance(payload, dict) or len(payload.get("points") or []) < 2:
                player.write_log("SYS: Visual Explainer selection cancelled.")
                return
            result, err = explainer.explain_lasso(payload, question, mode="explain", provider_hint=provider)
        else:
            result, err = explainer.explain_screen(
                question, scope=scope, mode=mode, provider_hint=provider
            )

        if result is None:
            if player is not None:
                player.write_log(f"ERR: Visual Explainer could not analyze the screen ({err}).")
            return

        _present_result(player, explainer, result, question=question, mode=mode, provider=provider)
        if player is not None:
            player.write_log(f"SYS: {result.summary[:240]}")
            if callable(getattr(player, "request_say", None)) and result.summary:
                player.request_say(
                    "[VISUAL EXPLAINER] Say this concisely in 1-2 short sentences. "
                    "Do not call tools: " + result.summary[:400]
                )
    except Exception as exc:
        if player is not None:
            try:
                player.write_log(f"ERR: Visual Explainer failed: {exc}")
            except Exception:
                pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters or {}
    mode = str(params.get("mode") or "explain").strip().lower()
    if mode not in ("explain", "area", "walkthrough", "cancel"):
        mode = "explain"
    scope = str(params.get("scope") or "active_window").strip().lower()
    if scope not in ("active_window", "full_screen"):
        scope = "active_window"
    question = " ".join(str(params.get("question") or "").split())[:700]
    provider = str(params.get("provider") or "").strip()

    explainer = _get_explainer()
    if mode == "cancel":
        explainer.walkthrough.cancel()
        if player is not None:
            for fn in ("clear_visual_pointer", "close_explanation_card"):
                if hasattr(player, fn):
                    try:
                        getattr(player, fn)()
                    except Exception:
                        pass
        return "Visual Explainer and walkthrough cancelled."

    if not question:
        question = "Explain what is visible on screen."

    threading.Thread(
        target=_run_explain,
        args=(player, question),
        kwargs={"mode": mode, "scope": scope, "provider": provider},
        daemon=True,
        name="jarvis-visual-explainer",
    ).start()

    if mode == "area":
        return "Select the screen area you want explained. Press Escape to cancel."
    if mode == "walkthrough":
        return "Analyzing the screen to start your guided walkthrough."
    return "Analyzing the screen now."
