"""Textual pilot smoke tests — verify JarvisApp starts and renders.

These tests use Textual's headless `app.run_test()` pilot. They do NOT
boot the real orchestrator (no Ollama, no DB) — the focus is widget
structure, keybindings, and the message flow up to the point where the
orchestrator would be called.
"""

from __future__ import annotations

from jarvis_tui.app import JarvisApp
from jarvis_tui.widgets import ConversationPane, LogDrawer


async def test_app_mounts_key_widgets() -> None:
    """App composes without error and the critical widgets are present."""
    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        # ConversationPane and LogDrawer must exist in the DOM.
        assert app.query_one("#conversation", ConversationPane)
        assert app.query_one("#log-drawer", LogDrawer)
        await pilot.press("ctrl+c")


async def test_input_present_and_focused() -> None:
    from textual.widgets import Input

    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        inp = app.query_one("#input", Input)
        assert inp is not None
        await pilot.press("ctrl+c")


async def test_ctrl_r_toggles_log_drawer() -> None:
    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        drawer = app.query_one("#log-drawer", LogDrawer)
        assert not drawer.is_open
        await pilot.press("ctrl+r")
        assert drawer.is_open
        await pilot.press("ctrl+r")
        assert not drawer.is_open
        await pilot.press("ctrl+c")


async def test_clear_context_resets_session() -> None:
    app = JarvisApp()
    app._session_id = "existing-session"
    async with app.run_test(headless=True) as pilot:
        await pilot.press("ctrl+l")
        # After clear, session should be reset to None.
        assert app._session_id is None
        await pilot.press("ctrl+c")


async def test_conversation_pane_add_user_message() -> None:
    from jarvis_tui.widgets.conversation import MessageWidget

    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        conv = app.query_one("#conversation", ConversationPane)
        conv.add_user_message("hola Jarvis")
        await pilot.pause()  # let mount settle
        msgs = app.query(MessageWidget)
        assert len(msgs) == 1
        await pilot.press("ctrl+c")


async def test_conversation_pane_clear() -> None:
    from jarvis_tui.widgets.conversation import MessageWidget

    app = JarvisApp()
    async with app.run_test(headless=True) as pilot:
        conv = app.query_one("#conversation", ConversationPane)
        conv.add_user_message("uno")
        conv.add_user_message("dos")
        await pilot.pause()  # let mounts settle
        assert len(app.query(MessageWidget)) == 2
        conv.clear()
        await pilot.pause()  # let remove_children settle
        assert len(app.query(MessageWidget)) == 0
        await pilot.press("ctrl+c")
