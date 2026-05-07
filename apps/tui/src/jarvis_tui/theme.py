"""Jarvis TUI colour palette and CSS constants."""

from __future__ import annotations

# TCSS (Textual CSS) injected by JarvisApp.CSS
APP_CSS = """
Screen {
    background: #0a0e14;
}

#header {
    height: 1;
    background: #0f1923;
    color: #4fc3f7;
    text-style: bold;
    padding: 0 2;
    dock: top;
}

#header-left {
    width: 1fr;
    content-align: left middle;
}

#header-right {
    width: auto;
    content-align: right middle;
    color: #546e7a;
}

#conversation {
    height: 1fr;
    background: #0a0e14;
    padding: 1 2;
    scrollbar-color: #263238;
    scrollbar-color-hover: #37474f;
}

.msg-user {
    color: #b0bec5;
    margin-bottom: 1;
}

.msg-user .label {
    color: #4fc3f7;
    text-style: bold;
}

.msg-assistant {
    color: #eceff1;
    margin-bottom: 1;
}

.msg-assistant .label {
    color: #80cbc4;
    text-style: bold;
}

.msg-error {
    color: #ef9a9a;
    margin-bottom: 1;
}

#thinking {
    height: 1;
    padding: 0 2;
    color: #546e7a;
    display: none;
}

#thinking.active {
    display: block;
}

#input-bar {
    height: 3;
    background: #0f1923;
    border-top: solid #1c2833;
    padding: 0 2;
    dock: bottom;
}

#input-bar Input {
    background: #0f1923;
    border: none;
    color: #eceff1;
    padding: 0 1;
    height: 1fr;
}

#input-bar Input:focus {
    border: none;
    background: #0f1923;
}

#log-drawer {
    height: 8;
    background: #0d1117;
    border-top: solid #1c2833;
    padding: 0 2;
    color: #546e7a;
    overflow-y: auto;
    display: none;
    dock: bottom;
}

#log-drawer.visible {
    display: block;
}

#log-drawer .log-entry {
    color: #455a64;
}

#log-drawer .log-entry.highlight {
    color: #80cbc4;
}

#status-bar {
    height: 1;
    background: #0f1923;
    color: #37474f;
    padding: 0 2;
    dock: bottom;
    border-top: solid #1a2332;
}
"""
