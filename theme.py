"""
theme.py

FitFindr's look: a Gradio theme plus the stylesheet in assets/fitfindr.css.

The idea is a thrift rack. The page stays quiet (fixture grey, label ink, a
denim accent) so the color comes from the clothes. The one loud thing is the
yellow price tag on a listing.
"""

import os

import gradio as gr

_CSS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fitfindr.css")

# One family, Archivo, with its width axis: wide for the wordmark and headings,
# normal for reading.
HEAD = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,100..900&display=swap">
<meta name="theme-color" content="#F2F3F5" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0D111F" media="(prefers-color-scheme: dark)">
"""

FONT = ["Archivo", "ui-sans-serif", "system-ui", "sans-serif"]

DENIM = gr.themes.Color(
    name="denim",
    c50="#EEF1FA", c100="#DCE2F4", c200="#B9C4E8", c300="#8E9DD6", c400="#6475BF",
    c500="#4456A6", c600="#2D3C8C", c700="#283672", c800="#1F2A5A", c900="#171F44", c950="#0F1530",
)

FIXTURE = gr.themes.Color(
    name="fixture",
    c50="#F2F3F5", c100="#ECEEF2", c200="#E1E4EA", c300="#BFC4D0", c400="#9AA0B2",
    c500="#747B90", c600="#596079", c700="#444A5F", c800="#262C44", c900="#151A2C", c950="#0D111F",
)

INK = "#14182E"


def build_theme() -> gr.themes.Base:
    return gr.themes.Base(
        primary_hue=DENIM,
        secondary_hue=DENIM,
        neutral_hue=FIXTURE,
        font=FONT,
        font_mono=["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
        radius_size=gr.themes.sizes.radius_md,
        spacing_size=gr.themes.sizes.spacing_md,
        text_size=gr.themes.sizes.text_md,
    ).set(
        # page and surfaces
        body_background_fill="#F2F3F5",
        body_background_fill_dark="#0D111F",
        body_text_color=INK,
        body_text_color_dark="#E9EBF3",
        body_text_color_subdued="#596079",
        body_text_color_subdued_dark="#A2A8BF",
        background_fill_primary="#FFFFFF",
        background_fill_primary_dark="#151A2C",
        background_fill_secondary="#F2F3F5",
        background_fill_secondary_dark="#11162A",
        border_color_primary="#E1E4EA",
        border_color_primary_dark="#262C44",
        color_accent="#2D3C8C",
        color_accent_soft="#EEF1FA",
        color_accent_soft_dark="#1F2A5A",
        link_text_color="#2D3C8C",
        link_text_color_dark="#9DB0FF",
        # blocks: flat panels with a hairline, no shadow
        block_background_fill="#FFFFFF",
        block_background_fill_dark="#151A2C",
        block_border_color="#E1E4EA",
        block_border_color_dark="#262C44",
        block_border_width="1px",
        block_shadow="none",
        block_radius="16px",
        block_padding="16px",
        # labels read as plain field labels, not coloured pills
        block_label_background_fill="transparent",
        block_label_background_fill_dark="transparent",
        block_label_text_color=INK,
        block_label_text_color_dark="#E9EBF3",
        block_label_text_size="15px",
        block_label_text_weight="600",
        block_label_border_width="0px",
        block_label_padding="0 0 6px 0",
        block_title_background_fill="transparent",
        block_title_background_fill_dark="transparent",
        block_title_text_color=INK,
        block_title_text_color_dark="#E9EBF3",
        block_title_text_size="15px",
        block_title_text_weight="600",
        block_title_padding="0 0 6px 0",
        block_info_text_color="#596079",
        block_info_text_color_dark="#A2A8BF",
        block_info_text_size="14px",
        # inputs
        input_background_fill="#FFFFFF",
        input_background_fill_dark="#11162A",
        input_border_color="#BFC4D0",
        input_border_color_dark="#3A4160",
        input_border_color_focus="#2D3C8C",
        input_border_color_focus_dark="#9DB0FF",
        input_border_width="1px",
        input_shadow="none",
        input_shadow_focus="0 0 0 3px rgba(47, 63, 143, 0.18)",
        input_shadow_focus_dark="0 0 0 3px rgba(157, 176, 255, 0.25)",
        input_radius="10px",
        input_text_size="16px",
        input_placeholder_color="#646B80",
        input_placeholder_color_dark="#8088A3",
        # buttons: ink for the main action, outlined for the rest
        button_large_radius="10px",
        button_small_radius="10px",
        button_large_padding="12px 22px",
        button_large_text_size="16px",
        button_large_text_weight="600",
        button_primary_background_fill=INK,
        button_primary_background_fill_hover="#2D3C8C",
        button_primary_background_fill_dark="#E9EBF3",
        button_primary_background_fill_hover_dark="#FFFFFF",
        button_primary_text_color="#FFFFFF",
        button_primary_text_color_dark=INK,
        button_primary_border_color=INK,
        button_primary_border_color_dark="#E9EBF3",
        button_primary_shadow="none",
        button_secondary_background_fill="#FFFFFF",
        button_secondary_background_fill_hover="#ECEEF2",
        button_secondary_background_fill_dark="#151A2C",
        button_secondary_background_fill_hover_dark="#1F2540",
        button_secondary_text_color=INK,
        button_secondary_text_color_dark="#E9EBF3",
        button_secondary_border_color="#BFC4D0",
        button_secondary_border_color_dark="#3A4160",
        button_cancel_background_fill="#FFFFFF",
        button_cancel_background_fill_hover="#FDE7E5",
        button_cancel_background_fill_dark="#151A2C",
        button_cancel_text_color="#B42318",
        button_cancel_text_color_dark="#FF9C92",
        button_cancel_border_color="#E8B4AE",
        button_cancel_border_color_dark="#5A2A2A",
        button_transition="background-color 120ms ease, border-color 120ms ease, color 120ms ease",
        # radio as a segmented control, slider in denim
        checkbox_label_background_fill="#FFFFFF",
        checkbox_label_background_fill_dark="#11162A",
        checkbox_label_background_fill_hover="#ECEEF2",
        checkbox_label_background_fill_hover_dark="#1F2540",
        checkbox_label_background_fill_selected=INK,
        checkbox_label_background_fill_selected_dark="#E9EBF3",
        checkbox_label_text_color=INK,
        checkbox_label_text_color_dark="#E9EBF3",
        checkbox_label_text_color_selected="#FFFFFF",
        checkbox_label_text_color_selected_dark=INK,
        checkbox_label_border_color="#BFC4D0",
        checkbox_label_border_color_dark="#3A4160",
        checkbox_label_shadow="none",
        checkbox_label_padding="10px 16px",
        checkbox_background_color_selected="#FFFFFF",
        checkbox_background_color_selected_dark=INK,
        checkbox_border_color_selected="#FFFFFF",
        checkbox_border_color_selected_dark=INK,
        slider_color="#2D3C8C",
        slider_color_dark="#9DB0FF",
        # chat bubbles
        chatbot_text_size="16px",
        panel_background_fill="#FFFFFF",
        panel_background_fill_dark="#151A2C",
        panel_border_color="#E1E4EA",
        panel_border_color_dark="#262C44",
        layout_gap="18px",
        section_header_text_weight="600",
        shadow_drop="none",
        shadow_drop_lg="0 12px 32px rgba(22, 27, 51, 0.12)",
        prose_text_size="16px",
        prose_header_text_weight="700",
    )


def css() -> str:
    with open(_CSS_PATH, encoding="utf-8") as f:
        return f.read()


def launch_kwargs() -> dict:
    """Everything demo.launch() needs for the look. Gradio 6 takes these at launch, not in gr.Blocks."""
    # footer_links=[] hides Gradio's own footer; the app has its own, with credits
    return {"theme": build_theme(), "css": css(), "head": HEAD, "footer_links": []}
