"""Render responsive HTML with compatibility for older Streamlit installs."""

import streamlit as st
import streamlit.components.v1 as components


def render_ui_frame(html: str, fallback_height: int) -> None:
    if hasattr(st, "iframe"):
        st.iframe(html, height="content")
    else:
        # Older versions only support fixed-height HTML frames. Keep overflow
        # accessible on narrow screens instead of clipping controls or text.
        components.html(html, height=fallback_height, scrolling=True)
