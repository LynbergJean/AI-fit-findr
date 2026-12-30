"""
app.py

FitFindr's web app, built with Gradio. The look lives in theme.py and
assets/fitfindr.css; the result cards and page header in cards.py.

There is one closet at a time. Visitors start on the demo closet; once they add
photos of their own clothes, FitFindr styles with those instead, and a banner
always says which one is in use. Each visitor's own closet is a private folder,
deleted when they leave (see wardrobe.py). Set FITFINDR_WARDROBE_DIR to keep one
shared closet instead.

Every request that reaches Gemini goes through guard.py first: text has a
length limit, and each visitor, and everyone together, a request limit.

Run with:
    python app.py
"""

import os
from contextlib import contextmanager

import gradio as gr

from agent import run_agent
from cards import (
    CATALOG_DIR,
    FOOTER,
    closet_banner,
    empty_state,
    finds_html,
    hero_html,
    inspiration_html,
    new_item_html,
    occasion_html,
    photo_data_uri,
    source_note,
    wardrobe_html,
)
from embeddings import build_index
from guard import (
    MAX_CHAT_CHARS,
    MAX_CLOSET_ITEMS,
    MAX_FILE_SIZE,
    MAX_HISTORY_MESSAGES,
    MAX_PHOTOS_PER_UPLOAD,
    MAX_SHORT_CHARS,
    check_text,
    limiter,
    visitor_id,
)
from stylist import CREATIVITY, DEFAULT_CREATIVITY, check_new_item, match_inspiration, outfits_for_occasion
from theme import launch_kwargs
from utils.data_loader import get_demo_closet, load_listings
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

CLOSET_TAB = "closet"

CHAT_PLACEHOLDER = """
**Shop secondhand, then style it.**

Ask for something to buy. Then ask how to wear it with the clothes in your closet, or for a caption to post it with.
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
    "You get up to three outfits made only from clothes in the closet you’re using.",
)
EMPTY_CHECK = empty_state(
    "Thinking of buying something?",
    "Add a photo of it, describe it, or both. You’ll see whether it goes with the closet you’re using, "
    "how to wear it, and whether that closet already has something like it.",
)
EMPTY_MATCH = empty_state(
    "Add a look you like",
    "Upload a photo of an outfit, from a magazine, a friend or a feed. "
    "Each piece is matched to the closest thing in the closet you’re using.",
)


def initialize():
    """Build the Pinecone index and clear out abandoned private closets."""
    swept = sweep_private_folders()
    if swept:
        print(f"Removed {swept} abandoned private wardrobes")
    try:
        count, embedded = build_index()
        print(f"✓ Pinecone index ready ({count} listings{', embedded just now' if embedded else ', unchanged'})")
    except Exception as e:
        print(f"Index build failed: {e}. Search may not work.")


def own_closet(folder: str | None) -> dict:
    return load_wardrobe(folder) if folder else {"items": []}


def current_closet(folder: str | None, use_demo: bool = False) -> tuple[dict, bool]:
    """
    The closet to style with, and whether it's the demo one. Your own clothes are
    used once you've added some, unless you chose the demo; otherwise the demo.
    """
    own = own_closet(folder)
    if own["items"] and not use_demo:
        return own, False
    return get_demo_closet(), True


@contextmanager
def show_errors():
    """Show a failure as a message in the page instead of a bare "Error"."""
    try:
        yield
    except gr.Error:
        raise
    except Exception as e:
        raise gr.Error(str(e)) from e


def allow(request: gr.Request | None, cost: int = 1) -> None:
    """Count a request to Gemini for this visitor, or stop it if they're over a limit."""
    limiter.take(visitor_id(request), cost)


def _with_source(html: str, closet: dict, is_demo: bool) -> str:
    return source_note(is_demo, len(closet["items"])) + html


# ── What to wear tab ──────────────────────────────────────────────────────────

def on_occasion(
    occasion: str, creativity: int, folder: str | None = None, use_demo: bool = False,
    request: gr.Request = None,
) -> str:
    with show_errors():
        occasion = check_text(occasion, MAX_SHORT_CHARS, "occasion")
        if occasion:
            allow(request)
        closet, is_demo = current_closet(folder, use_demo)
        return _with_source(occasion_html(outfits_for_occasion(closet, occasion, creativity)), closet, is_demo)


# ── Check an item tab ─────────────────────────────────────────────────────────

def on_check_item(
    photo_path: str | None, description: str, creativity: int, folder: str | None = None, use_demo: bool = False,
    request: gr.Request = None,
) -> str:
    with show_errors():
        description = check_text(description, MAX_SHORT_CHARS, "description")
        closet, is_demo = current_closet(folder, use_demo)
        photo = open_photo(photo_path) if photo_path else None
        if photo is not None or description:
            allow(request)
        result = check_new_item(closet, photo, description, creativity)
        html = new_item_html(result, photo_data_uri(photo) if photo is not None else None)
        return _with_source(html, closet, is_demo)


# ── Match a look tab ──────────────────────────────────────────────────────────

def on_match_look(
    photo_path: str | None, creativity: int, folder: str | None = None, use_demo: bool = False,
    request: gr.Request = None,
) -> str:
    if not photo_path:
        raise gr.Error("Add a photo of the look first.")
    with show_errors():
        closet, is_demo = current_closet(folder, use_demo)
        photo = open_photo(photo_path)
        allow(request)
        result = match_inspiration(closet, photo, creativity)
        return _with_source(inspiration_html(result), closet, is_demo)


# ── The closet: banner and My closet tab ──────────────────────────────────────

def closet_view(folder: str | None, use_demo: bool, selected: str | None = None):
    """Everything that shows which closet is in use: banner, its two buttons, the My closet tab and item picker."""
    own = own_closet(folder)
    count = len(own["items"])
    _, is_demo = current_closet(folder, use_demo)
    add = gr.update(value="Add more clothes" if count else "Add my clothes")
    if not count:
        switch = gr.update(visible=False)
    elif is_demo:
        switch = gr.update(visible=True, value=f"Use my closet ({count})")
    else:
        switch = gr.update(visible=True, value="Use the demo closet")
    choices = [(item["name"], item["id"]) for item in own["items"]]
    if selected not in [item_id for _, item_id in choices]:
        selected = None
    return (
        closet_banner(count, is_demo), add, switch,
        wardrobe_html(own, get_demo_closet()), gr.update(choices=choices, value=selected),
    )


def on_load():
    """Give this visitor a closet folder of their own."""
    folder = shared_folder() or new_private_folder()
    return (folder, False, *closet_view(folder, False))


def on_switch(folder: str | None, use_demo: bool):
    """Flip between the visitor's own closet and the demo closet."""
    own_items = own_closet(folder)["items"]
    use_demo = bool(own_items) and not use_demo
    return (use_demo, *closet_view(folder, use_demo))


def on_add_photos(
    paths: list[str] | None, folder: str | None, request: gr.Request = None, progress=gr.Progress(),
):
    if not paths:
        raise gr.Error("Choose at least one photo first.")
    if not folder:
        raise gr.Error("Reload the page and try again.")
    if len(paths) > MAX_PHOTOS_PER_UPLOAD:
        raise gr.Error(f"Add up to {MAX_PHOTOS_PER_UPLOAD} photos at a time.")
    if len(own_closet(folder)["items"]) >= MAX_CLOSET_ITEMS:
        raise gr.Error(f"Your closet is full ({MAX_CLOSET_ITEMS} pieces). Remove some to add more.")
    with show_errors():
        allow(request, cost=len(paths))
    added, problems = [], []
    for path in progress.tqdm(paths, desc="Looking at your photos…"):
        if len(own_closet(folder)["items"]) >= MAX_CLOSET_ITEMS:
            problems.append(f"- **{os.path.basename(path)}**: your closet is full ({MAX_CLOSET_ITEMS} pieces)")
            continue
        try:
            added += add_photo(path, folder)
        except Exception as e:  # keep going, so one bad photo doesn't lose the rest
            problems.append(f"- **{os.path.basename(path)}**: {e}")

    lines = []
    if added:
        lines.append(
            f"Added {len(added)} to your closet: " + ", ".join(item["name"] for item in added)
            + ". FitFindr now styles with your clothes."
        )
    if problems:
        lines.append("Couldn’t add:\n" + "\n".join(problems))
    # Adding clothes means you want to use them: switch off the demo
    return (None, "\n\n".join(lines), False, *closet_view(folder, False))


def on_select_item(item_id: str | None, folder: str | None):
    item = next((i for i in own_closet(folder)["items"] if i["id"] == item_id), None)
    if item is None:
        return "", None, "", ""
    return item["name"], item["category"], ", ".join(item["colors"]), ", ".join(item["style_tags"])


def on_save_item(item_id, name, category, colors, style_tags, folder, use_demo):
    if not item_id or not folder:
        raise gr.Error("Pick an item first.")
    with show_errors():
        update_item(folder, item_id, name, category, colors, style_tags)
    return closet_view(folder, use_demo, item_id)


def on_remove_item(item_id, folder, use_demo):
    if not item_id or not folder:
        raise gr.Error("Pick an item first.")
    remove_item(folder, item_id)
    return closet_view(folder, use_demo)


def go_to_closet():
    return gr.Tabs(selected=CLOSET_TAB)


# ── Chat tab ──────────────────────────────────────────────────────────────────

def respond(
    user_message: str, chat_history: list, creativity: int, agent_state: dict,
    folder: str | None = None, use_demo: bool = False, request: gr.Request = None,
):
    """Handle a user message and return the updated chat, plus the latest finds."""
    with show_errors():
        user_message = check_text(user_message, MAX_CHAT_CHARS, "message")
    if not user_message:
        return "", chat_history, agent_state, finds_html(agent_state.get("last_search_results"))
    with show_errors():
        allow(request)

    # Read it every time, so newly added clothes and a switch of closet both count
    agent_state["wardrobe"], _ = current_closet(folder, use_demo)
    agent_state["creativity"] = creativity

    # Only the latest messages go back to the model, so a long chat stays cheap
    conversation_history = agent_state.get("conversation_history", [])[-MAX_HISTORY_MESSAGES:]
    with show_errors():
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
        # This visitor's private closet folder; deleted when their session ends
        session_folder = gr.State(None, time_to_live=PRIVATE_MAX_AGE, delete_callback=delete_private_folder)
        # True when they've chosen the demo closet even though they have their own
        use_demo = gr.State(False)

        with gr.Row(elem_id="ff-closet-bar", equal_height=True):
            with gr.Column(scale=3, min_width=320, elem_id="ff-closet-status"):
                banner = gr.HTML(closet_banner(0, True), apply_default_css=False)
                with gr.Row(elem_id="ff-closet-actions"):
                    add_clothes_btn = gr.Button("Add my clothes", variant="primary", size="sm", scale=0)
                    switch_btn = gr.Button("Use the demo closet", size="sm", scale=0, visible=False)
            with gr.Column(scale=2, min_width=260):
                creativity = gr.Slider(
                    minimum=min(CREATIVITY), maximum=max(CREATIVITY), step=1, value=DEFAULT_CREATIVITY,
                    label="Creativity",
                    info="From classic (1) to bold (5)",
                    elem_id="ff-creativity",
                    buttons=[],
                )

        with gr.Tabs(elem_id="ff-tabs") as tabs:
            with gr.Tab("Find & chat", id="shop"):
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
                            max_length=MAX_CHAT_CHARS,
                            submit_btn="Send",
                            elem_id="ff-message",
                        )
                    with gr.Column(scale=5, min_width=320):
                        finds = gr.HTML(finds_html(None), apply_default_css=False)

            with gr.Tab("What to wear", id="occasion"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes="ff-panel"):
                            occasion = gr.Textbox(
                                label="What’s the occasion?",
                                placeholder="Outdoor wedding in October, semi-formal…",
                                max_length=MAX_SHORT_CHARS,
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

            with gr.Tab("Check an item", id="check"):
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
                                max_length=MAX_SHORT_CHARS,
                                lines=2,
                            )
                            check_btn = gr.Button("Will it pair well?", variant="primary")
                    with gr.Column(scale=7, min_width=340):
                        check_result = gr.HTML(EMPTY_CHECK, apply_default_css=False)

            with gr.Tab("Match a look", id="match"):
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

            with gr.Tab("My closet", id=CLOSET_TAB):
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
                            add_btn = gr.Button("Add to my closet", variant="primary")
                        add_status = gr.Markdown(elem_classes="ff-status")

                        with gr.Accordion("Fix or remove an item", open=False, elem_classes="ff-accordion"):
                            item_picker = gr.Dropdown(label="Item", choices=[])
                            item_name = gr.Textbox(label="Name")
                            item_category = gr.Dropdown(label="Category", choices=list(CATEGORIES), value=None)
                            item_colors = gr.Textbox(label="Colors", placeholder="black, white…")
                            item_tags = gr.Textbox(label="Style tags", placeholder="minimal, streetwear…")
                            with gr.Row():
                                save_btn = gr.Button("Save changes")
                                remove_btn = gr.Button("Remove from my closet", variant="stop")
                    with gr.Column(scale=7, min_width=340):
                        wardrobe_view = gr.HTML(apply_default_css=False)

        gr.HTML(FOOTER, apply_default_css=False)

        # Event handlers
        closet_outputs = [banner, add_clothes_btn, switch_btn, wardrobe_view, item_picker]

        chat_inputs = [msg, chatbot, creativity, agent_state, session_folder, use_demo]
        chat_outputs = [msg, chatbot, agent_state, finds]
        msg.submit(fn=respond, inputs=chat_inputs, outputs=chat_outputs)
        chatbot.example_select(fn=on_chat_example, outputs=msg).then(
            fn=respond, inputs=chat_inputs, outputs=chat_outputs,
        )

        gr.on(
            triggers=[occasion_btn.click, occasion.submit],
            fn=on_occasion,
            inputs=[occasion, creativity, session_folder, use_demo],
            outputs=occasion_result,
        )
        check_btn.click(
            fn=on_check_item,
            inputs=[new_photo, new_description, creativity, session_folder, use_demo],
            outputs=check_result,
        )
        look_btn.click(
            fn=on_match_look,
            inputs=[look_photo, creativity, session_folder, use_demo],
            outputs=look_result,
        )

        demo.load(fn=on_load, outputs=[session_folder, use_demo, *closet_outputs])
        add_clothes_btn.click(fn=go_to_closet, outputs=tabs)
        switch_btn.click(fn=on_switch, inputs=[session_folder, use_demo], outputs=[use_demo, *closet_outputs])
        add_btn.click(
            fn=on_add_photos,
            inputs=[photos, session_folder],
            outputs=[photos, add_status, use_demo, *closet_outputs],
        )
        item_picker.change(
            fn=on_select_item,
            inputs=[item_picker, session_folder],
            outputs=[item_name, item_category, item_colors, item_tags],
        )
        save_btn.click(
            fn=on_save_item,
            inputs=[item_picker, item_name, item_category, item_colors, item_tags, session_folder, use_demo],
            outputs=closet_outputs,
        )
        remove_btn.click(
            fn=on_remove_item,
            inputs=[item_picker, session_folder, use_demo],
            outputs=closet_outputs,
        )

    return demo


if __name__ == "__main__":
    initialize()
    demo = build_interface()
    demo.queue(default_concurrency_limit=4, max_size=40)
    # The catalog photos are served as files; nothing else on disk is
    demo.launch(max_file_size=MAX_FILE_SIZE, allowed_paths=[CATALOG_DIR], **launch_kwargs())
