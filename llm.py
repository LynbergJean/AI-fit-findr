"""
llm.py

Shared Gemini helpers: one place to configure the model, and one place to
turn a JSON reply into Python data.
"""

import json
import os

from dotenv import load_dotenv
import google.generativeai as genai

load_dotenv()

DEFAULT_MODEL = "gemini-2.5-flash"

# Gemini 2.5 spends part of this budget on internal "thinking" before it writes
# anything, so a small limit gives cut-off or empty replies.
MAX_OUTPUT_TOKENS = 8192


class LLMError(Exception):
    """The model gave no usable answer. The message is safe to show to a user."""


def get_model(temperature: float = 0.7, json_output: bool = False):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not set. Add it to .env.")
    genai.configure(api_key=api_key)

    config = {"temperature": temperature, "max_output_tokens": MAX_OUTPUT_TOKENS}
    if json_output:
        config["response_mime_type"] = "application/json"

    return genai.GenerativeModel(
        os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL,
        generation_config=genai.GenerationConfig(**config),
    )


def ask_json(parts: list, temperature: float = 0.7) -> dict:
    """Send text and/or PIL images to Gemini and return its reply as a dict."""
    model = get_model(temperature=temperature, json_output=True)
    response = model.generate_content(parts)
    try:
        data = json.loads(response.text)
    except ValueError as e:  # blocked or empty reply, or invalid JSON
        raise LLMError("Gemini didn't return a usable answer. Please try again.") from e
    if not isinstance(data, dict):
        raise LLMError("Gemini didn't return a usable answer. Please try again.")
    return data
