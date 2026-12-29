"""
app.py

FitFindr's web app, built with Gradio. The look lives in theme.py and
assets/fitfindr.css; the result cards and page header in cards.py.

Each visitor gets a private wardrobe folder, deleted when they leave (see
wardrobe.py). Set FITFINDR_WARDROBE_DIR to keep one shared wardrobe instead.

Run with:
    python app.py
"""

import os
from contextlib import contextmanager

import gradio as gr

from agent import run_agent
from cards import (
    FOOTER,
    empty_state,
    finds_html,
    hero_html,
    inspiration_html,
    new_item_html,
    occasion_html,
    photo_data_uri,
    wardrobe_html,
)
from embeddings import build_index
from stylist import CREATIVITY, DEFAULT_CREATIVITY, check_new_item, match_inspiration, outfits_for_occasion
from theme import launch_kwargs
from utils.data_loader import get_example_wardrobe, load_listings
from vision import CATEGORIES, open_photo
from wardrobe import (
    PRIVATE_MAX_AGE,
    add_photo,
    delete_private_folder,
    load_wardrobe,
    new_private_folder,
    remove_item,
    shared_folder,
    sweep_private_folders,
    update_item,
)

MY_WARDROBE = "My wardrobe"
EXAMPLE_WARDROBE = "Example wardrobe"

CHAT_PLACEHOLDER = """
**Shop secondhand, then style it.**

Ask for something to buy. Then ask how to wear it with your wardrobe, or for a caption to post it with.
"""

CHAT_EXAMPLES = [
    "Find me a cozy layer under $40",
    "Black jeans",
    "A dress under $30",
    "Striped shirt, size M",
    "A handbag for everyday",
]

UPLOAD_PROMPT = "Drop a photo here, or click to choose one"

EMPTY_OCCASION = empty_state(
    "Describe where you’re going",
    "Say the occasion, and add the dress code, weather or setting if you know them. "
    "You get up to three outfits made only from clothes in your wardrobe.",
)
EMPTY_CHECK = empty_state(
    "Thinking of buying something?",
    "Add a photo of it, describe it, or both. You’ll see whether it goes with what you own, "
    "how to wear it, and whether you already have something like it.",
)
EMPTY_MATCH = empty_state(
    "Add a look you like",
    "Upload a photo of an outfit, from a magazine, a friend or a feed. "
    "Each piece is matched to the closest thing in your wardrobe.",
)


def initialize():
    """Build the Pinecone index and clear out abandoned private wardrobes."""
    swept = sweep_private_folders()
    if swept:
        print(f"Removed {swept} abandoned private wardrobes")
    try:
        count = build_index()
        print(f"✓ Pinecone index ready ({count} listings)")
    except Exception as e:
        print(f"Index build failed: {e}. Search may not work.")


def get_wardrobe(choice: str, folder: str | None = None) -> dict:
    if choice != MY_WARDROBE:
        return get_example_wardrobe()
    return load_wardrobe(folder) if folder else {"items": []}


@contextmanager
def show_errors():
    """Show a failure as a message in the page instead of a bare "Error"."""
    try:
        yield
    except gr.Error:
        raise
    except Exception as e:
        raise gr.Error(str(e)) from e


# ── What to wear tab ──────────────────────────────────────────────────────────

def on_occasion(occasion: str, wardrobe_choice: str, creativity: int, folder: str | None = None) -> str:
    with show_errors():
        return occasion_html(outfits_for_occasion(get_wardrobe(wardrobe_choice, folder), occasion, creativity))


# ── Check an item tab ─────────────────────────────────────────────────────────

def on_check_item(
    photo_path: str | None, description: str, wardrobe_choice: str, creativity: int, folder: str | None = None,
) -> str:
    with show_errors():
        photo = open_photo(photo_path) if photo_path else None
        result = check_new_item(get_wardrobe(wardrobe_choice, folder), photo, description, creativity)
        return new_item_html(result, photo_data_uri(photo) if photo is not None else None)


# ── Match a look tab ──────────────────────────────────────────────────────────

def on_match_look(photo_path: str | None, wardrobe_choice: str, creativity: int, folder: str | None = None) -> str:
    if not photo_path:
        raise gr.Error("Add a photo of the look first.")
    with show_errors():
        result = match_inspiration(get_wardrobe(wardrobe_choice, folder), open_photo(photo_path), creativity)
        return inspiration_html(result)


# ── My wardrobe tab ───────────────────────────────────────────────────────────

def refresh_wardrobe(folder: str | None, selected: str | None = None):
    """Current wardrobe cards and the item picker."""
    wardrobe = load_wardrobe(folder) if folder else {"items": []}
    choices = [(item["name"], item["id"]) for item in wardrobe["items"]]
    if selected not in [item_id for _, item_id in choices]:
        selected = None
    return wardrobe_html(wardrobe, get_example_wardrobe()), gr.update(choices=choices, value=selected)


def on_load():
    """Give this visitor a wardrobe folder, and start on it once it has something in it."""
    folder = shared_folder() or new_private_folder()
    has_items = bool(load_wardrobe(folder)["items"])
    return (folder, MY_WARDROBE if has_items else EXAMPLE_WARDROBE, *refresh_wardrobe(folder))


def on_add_photos(paths: list[str] | None, wardrobe_choice: str, folder: str | None, progress=gr.Progress()):
    if not paths:
        raise gr.Error("Choose at least one photo first.")
    if not folder:
        raise gr.Error("Reload the page and try again.")
    added, problems = [], []
    for path in progress.tqdm(paths, desc="Looking at your photos…"):
        try:
            added += add_photo(path, folder)
        except Exception as e:  # keep going, so one bad photo doesn't lose the rest
            problems.append(f"- **{os.path.basename(path)}**: {e}")

    lines = []
    if added:
        wardrobe_choice = MY_WARDROBE
        lines.append(f"Added {len(added)}: " + ", ".join(item["name"] for item in added) + ".")
    if problems:
        lines.append("Couldn’t add:\n" + "\n".join(problems))
    return (None, "\n\n".join(lines), wardrobe_choice, *refresh_wardrobe(folder))


def on_select_item(item_id: str | None, folder: str | None):
    items = load_wardrobe(folder)["items"] if folder else []
    item = next((i for i in items if i["id"] == item_id), None)
    if item is None:
        return "", None, "", ""
    return item["name"], item["category"], ", ".join(item["colors"]), ", ".join(item["style_tags"])


def on_save_item(item_id, name, category, colors, style_tags, folder):
    if not item_id or not folder:
        raise gr.Error("Pick an item first.")
    with show_errors():
        update_item(folder, item_id, name, category, colors, style_tags)
    return refresh_wardrobe(folder, item_id)


def on_remove_item(item_id, folder):
    if not item_id or not folder:
        raise gr.Error("Pick an item first.")
    remove_item(folder, item_id)
    return refresh_wardrobe(folder)


# ── Chat tab ──────────────────────────────────────────────────────────────────

def respond(
    user_message: str, chat_history: list, wardrobe_choice: str, creativity: int, agent_state: dict,
    folder: str | None = None,
):
    """Handle a user message and return the updated chat, plus the latest finds."""
    if not user_message.strip():
        return "", chat_history, agent_state, finds_html(agent_state.get("last_search_results"))

    # Read it every time, so newly added clothes and a changed choice both count
    agent_state["wardrobe"] = get_wardrobe(wardrobe_choice, folder)
    agent_state["creativity"] = creativity

    conversation_history = agent_state.get("conversation_history", [])
    response, conversation_history, agent_state = run_agent(
        user_message=user_message,
        conversation_history=conversation_history,
        state=agent_state,
    )
    agent_state["conversation_history"] = conversation_history

    chat_history = chat_history + [
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": response},
    ]
    return "", chat_history, agent_state, finds_html(agent_state.get("last_search_results"))


def on_chat_example(evt: gr.SelectData) -> str:
    return evt.value["text"]


# ── Layout ────────────────────────────────────────────────────────────────────

def build_interface():
    with gr.Blocks(title="FitFindr: secondhand finds, styled with your wardrobe") as demo:
        gr.HTML(hero_html(load_listings()), elem_id="ff-header", apply_default_css=False)

        agent_state = gr.State({})
        # This visitor's private wardrobe folder; deleted when their session ends
        session_folder = gr.State(None, time_to_live=PRIVATE_MAX_AGE, delete_callback=delete_private_folder)

        with gr.Row(elem_id="ff-settings", equal_height=True):
            wardrobe_choice = gr.Radio(
                choices=[MY_WARDROBE, EXAMPLE_WARDROBE],
                value=EXAMPLE_WARDROBE,
                label="Style with",
                elem_id="ff-style-with",
                scale=3,
            )
            creativity = gr.Slider(
                minimum=min(CREATIVITY), maximum=max(CREATIVITY), step=1, value=DEFAULT_CREATIVITY,
                label="Creativity",
                info="From classic (1) to bold (5)",
                elem_id="ff-creativity",
                buttons=[],
                scale=2,
            )

        with gr.Tabs(elem_id="ff-tabs"):
            with gr.Tab("Find & chat"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=7, min_width=340):
                        chatbot = gr.Chatbot(
                            elem_id="ff-chat",
                            label="Chat",
                            show_label=False,
                            height=560,
                            placeholder=CHAT_PLACEHOLDER,
                            examples=[{"text": text} for text in CHAT_EXAMPLES],
                            layout="bubble",
                            buttons=["copy"],
                        )
                        msg = gr.Textbox(
                            label="Message",
                            show_label=False,
                            placeholder="Find me a hoodie under $30…",
                            submit_btn="Send",
                            elem_id="ff-message",
                        )
                    with gr.Column(scale=5, min_width=320):
                        finds = gr.HTML(finds_html(None), apply_default_css=False)

            with gr.Tab("What to wear"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes="ff-panel"):
                            occasion = gr.Textbox(
                                label="What’s the occasion?",
                                placeholder="Outdoor wedding in October, semi-formal…",
                                lines=2,
                            )
                            occasion_btn = gr.Button("Get outfit ideas", variant="primary")
                        gr.Examples(
                            examples=["First date at a wine bar", "Job interview at a startup", "Rainy day running errands"],
                            inputs=occasion,
                            label="Or try one of these",
                            elem_id="ff-occasion-examples",
                        )
                    with gr.Column(scale=7, min_width=340):
                        occasion_result = gr.HTML(EMPTY_OCCASION, apply_default_css=False)

            with gr.Tab("Check an item"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes="ff-panel"):
                            new_photo = gr.Image(
                                label="Photo of the item", type="filepath", height=260,
                                placeholder=UPLOAD_PROMPT, sources=["upload"],
                            )
                            new_description = gr.Textbox(
                                label="Or describe it (you can do both)",
                                placeholder="Burgundy suede loafers…",
                                lines=2,
                            )
                            check_btn = gr.Button("Will it pair well?", variant="primary")
                    with gr.Column(scale=7, min_width=340):
                        check_result = gr.HTML(EMPTY_CHECK, apply_default_css=False)

            with gr.Tab("Match a look"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes="ff-panel"):
                            look_photo = gr.Image(
                                label="Photo of a look you like", type="filepath", height=340,
                                placeholder=UPLOAD_PROMPT, sources=["upload"],
                            )
                            look_btn = gr.Button("Match it with my clothes", variant="primary")
                    with gr.Column(scale=7, min_width=340):
                        look_result = gr.HTML(EMPTY_MATCH, apply_default_css=False)

            with gr.Tab("My wardrobe"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes="ff-panel"):
                            photos = gr.File(
                                label="Add photos of your clothes",
                                file_count="multiple",
                                file_types=["image"],
                                type="filepath",
                                elem_id="ff-wardrobe-upload",
                            )
                            gr.Markdown(
                                "One photo can show several pieces. Your photos stay in this browser session "
                                "and are deleted when you leave.",
                                elem_classes="ff-help",
                            )
                            add_btn = gr.Button("Add to my wardrobe", variant="primary")
                        add_status = gr.Markdown(elem_classes="ff-status")

                        with gr.Accordion("Fix or remove an item", open=False, elem_classes="ff-accordion"):
                            item_picker = gr.Dropdown(label="Item", choices=[])
                            item_name = gr.Textbox(label="Name")
                            item_category = gr.Dropdown(label="Category", choices=list(CATEGORIES), value=None)
                            item_colors = gr.Textbox(label="Colors", placeholder="black, white…")
                            item_tags = gr.Textbox(label="Style tags", placeholder="minimal, streetwear…")
                            with gr.Row():
                                save_btn = gr.Button("Save changes")
                                remove_btn = gr.Button("Remove from wardrobe", variant="stop")
                    with gr.Column(scale=7, min_width=340):
                        wardrobe_view = gr.HTML(apply_default_css=False)

        gr.HTML(FOOTER, apply_default_css=False)

        # Event handlers
        chat_inputs = [msg, chatbot, wardrobe_choice, creativity, agent_state, session_folder]
        chat_outputs = [msg, chatbot, agent_state, finds]
        msg.submit(fn=respond, inputs=chat_inputs, outputs=chat_outputs)
        chatbot.example_select(fn=on_chat_example, outputs=msg).then(
            fn=respond, inputs=chat_inputs, outputs=chat_outputs,
        )

        gr.on(
            triggers=[occasion_btn.click, occasion.submit],
            fn=on_occasion,
            inputs=[occasion, wardrobe_choice, creativity, session_folder],
            outputs=occasion_result,
        )

        check_btn.click(
            fn=on_check_item,
            inputs=[new_photo, new_description, wardrobe_choice, creativity, session_folder],
            outputs=check_result,
        )

        look_btn.click(
            fn=on_match_look,
            inputs=[look_photo, wardrobe_choice, creativity, session_folder],
            outputs=look_result,
        )

        demo.load(fn=on_load, outputs=[session_folder, wardrobe_choice, wardrobe_view, item_picker])
        add_btn.click(
            fn=on_add_photos,
            inputs=[photos, wardrobe_choice, session_folder],
            outputs=[photos, add_status, wardrobe_choice, wardrobe_view, item_picker],
        )
        item_picker.change(
            fn=on_select_item,
            inputs=[item_picker, session_folder],
            outputs=[item_name, item_category, item_colors, item_tags],
        )
        save_btn.click(
            fn=on_save_item,
            inputs=[item_picker, item_name, item_category, item_colors, item_tags, session_folder],
            outputs=[wardrobe_view, item_picker],
        )
        remove_btn.click(
            fn=on_remove_item,
            inputs=[item_picker, session_folder],
            outputs=[wardrobe_view, item_picker],
        )

    return demo


if __name__ == "__main__":
    initialize()
    demo = build_interface()
    demo.launch(**launch_kwargs())
