"""
app.py

Gradio chat interface 

Run with:
    python app.py
"""

import os
from contextlib import contextmanager

import gradio as gr

from agent import run_agent
from cards import inspiration_html, new_item_html, occasion_html, wardrobe_html
from embeddings import build_index
from stylist import CREATIVITY, DEFAULT_CREATIVITY, check_new_item, match_inspiration, outfits_for_occasion
from utils.data_loader import get_example_wardrobe
from vision import CATEGORIES, open_photo
from wardrobe import add_photo, load_wardrobe, remove_item, update_item

MY_WARDROBE = "My wardrobe"
EXAMPLE_WARDROBE = "Example wardrobe"


def initialize():
    """Build Pinecone index on startup """
    try:
        count = build_index()
        print(f"✓ Pinecone index ready ({count} listings)")
    except Exception as e:
        print(f"Index build failed: {e}. Search may not work.")


def get_wardrobe(choice: str) -> dict:
    return load_wardrobe() if choice == MY_WARDROBE else get_example_wardrobe()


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

def on_occasion(occasion: str, wardrobe_choice: str, creativity: int) -> str:
    with show_errors():
        return occasion_html(outfits_for_occasion(get_wardrobe(wardrobe_choice), occasion, creativity))


# ── Check a new item tab ──────────────────────────────────────────────────────

def on_check_item(photo_path: str | None, description: str, wardrobe_choice: str, creativity: int) -> str:
    with show_errors():
        photo = open_photo(photo_path) if photo_path else None
        result = check_new_item(get_wardrobe(wardrobe_choice), photo, description, creativity)
        return new_item_html(result)


# ── Match a look tab ──────────────────────────────────────────────────────────

def on_match_look(photo_path: str | None, wardrobe_choice: str, creativity: int) -> str:
    if not photo_path:
        raise gr.Error("Add a photo of the look first.")
    with show_errors():
        result = match_inspiration(get_wardrobe(wardrobe_choice), open_photo(photo_path), creativity)
        return inspiration_html(result)


# ── My wardrobe tab ───────────────────────────────────────────────────────────

def refresh_wardrobe(selected: str | None = None):
    """Current wardrobe cards and the item picker."""
    wardrobe = load_wardrobe()
    choices = [(item["name"], item["id"]) for item in wardrobe["items"]]
    if selected not in [item_id for _, item_id in choices]:
        selected = None
    return wardrobe_html(wardrobe), gr.update(choices=choices, value=selected)


def on_load():
    """Start on the user's own wardrobe once it has something in it."""
    has_items = bool(load_wardrobe()["items"])
    return (MY_WARDROBE if has_items else EXAMPLE_WARDROBE, *refresh_wardrobe())


def on_add_photos(paths: list[str] | None, wardrobe_choice: str, progress=gr.Progress()):
    if not paths:
        raise gr.Error("Choose at least one photo first.")
    added, problems = [], []
    for path in progress.tqdm(paths, desc="Looking at your photos"):
        try:
            added += add_photo(path)
        except Exception as e:  # keep going, so one bad photo doesn't lose the rest
            problems.append(f"- **{os.path.basename(path)}**: {e}")

    lines = []
    if added:
        wardrobe_choice = MY_WARDROBE
        lines.append(f"Added {len(added)}: " + ", ".join(item["name"] for item in added) + ".")
    if problems:
        lines.append("Couldn't add:\n" + "\n".join(problems))
    return (None, "\n\n".join(lines), wardrobe_choice, *refresh_wardrobe())


def on_select_item(item_id: str | None):
    item = next((i for i in load_wardrobe()["items"] if i["id"] == item_id), None)
    if item is None:
        return "", None, "", ""
    return item["name"], item["category"], ", ".join(item["colors"]), ", ".join(item["style_tags"])


def on_save_item(item_id, name, category, colors, style_tags):
    if not item_id:
        raise gr.Error("Pick an item first.")
    with show_errors():
        update_item(item_id, name, category, colors, style_tags)
    return refresh_wardrobe(item_id)


def on_remove_item(item_id):
    if not item_id:
        raise gr.Error("Pick an item first.")
    remove_item(item_id)
    return refresh_wardrobe()


# ── Chat tab ──────────────────────────────────────────────────────────────────

def respond(user_message: str, chat_history: list, wardrobe_choice: str, creativity: int, agent_state: dict):
    """Handle a user message and return the updated chat."""
    if not user_message.strip():
        return "", chat_history, agent_state

    # Read it every time, so newly added clothes and a changed choice both count
    agent_state["wardrobe"] = get_wardrobe(wardrobe_choice)
    agent_state["creativity"] = creativity

    # Get conversation history from state
    conversation_history = agent_state.get("conversation_history", [])

    # Run agent
    response, conversation_history, agent_state = run_agent(
        user_message=user_message,
        conversation_history=conversation_history,
        state=agent_state,
    )

    # Save updated history back to state
    agent_state["conversation_history"] = conversation_history

    # Update Gradio chat display
    chat_history.append({"role": "user", "content": user_message})
    chat_history.append({"role": "assistant", "content": response})

    return "", chat_history, agent_state


def build_interface():
    with gr.Blocks(title="FitFindr", theme=gr.themes.Soft()) as demo:
        gr.Markdown("""
# FitFindr 🛍️
Find secondhand pieces and get outfit ideas from the clothes you already own.
        """)

        agent_state = gr.State({})

        with gr.Row():
            wardrobe_choice = gr.Radio(
                choices=[MY_WARDROBE, EXAMPLE_WARDROBE],
                value=EXAMPLE_WARDROBE,
                label="Style with",
            )
            creativity = gr.Slider(
                minimum=min(CREATIVITY), maximum=max(CREATIVITY), step=1, value=DEFAULT_CREATIVITY,
                label="Creativity",
                info="1 is safe and classic, 5 is bold and experimental",
            )

        with gr.Tabs():
            with gr.Tab("Find & chat"):
                gr.Markdown(
                    '**Try:** "Find me a cozy fall layer under $40" → '
                    '"Can you style that with my wardrobe?" → "Give me a caption for it"'
                )
                chatbot = gr.Chatbot(label="FitFindr", height=500)

                with gr.Row():
                    msg = gr.Textbox(
                        label="Message",
                        placeholder="e.g. Find me a vintage graphic tee under $30...",
                        scale=4,
                    )
                    send_btn = gr.Button("Send", variant="primary", scale=1)

                gr.Examples(
                    examples=[
                        "Find me a cozy fall layer under $40",
                        "Looking for vintage graphic tees",
                        "I need black combat boots",
                        "Something cottagecore for summer",
                        "90s streetwear vibes, size M",
                    ],
                    inputs=msg,
                    label="Try these",
                )

            with gr.Tab("What to wear"):
                occasion = gr.Textbox(
                    label="What's the occasion?",
                    placeholder="e.g. Outdoor wedding in October, semi-formal",
                )
                gr.Examples(
                    examples=["First date at a wine bar", "Job interview at a startup", "Rainy day running errands"],
                    inputs=occasion,
                    label="Try these",
                )
                occasion_btn = gr.Button("Get outfit ideas", variant="primary")
                occasion_result = gr.HTML()

            with gr.Tab("Check a new item"):
                gr.Markdown("Thinking of buying something? See if it goes with what you own.")
                with gr.Row():
                    new_photo = gr.Image(label="Photo of the item", type="filepath", height=280)
                    new_description = gr.Textbox(
                        label="Or describe it (you can do both)",
                        placeholder="e.g. Burgundy suede loafers",
                        lines=3,
                    )
                check_btn = gr.Button("Will it pair well?", variant="primary")
                check_result = gr.HTML()

            with gr.Tab("Match a look"):
                gr.Markdown("Add a photo of an outfit you like, and recreate it with clothes you already own.")
                look_photo = gr.Image(label="Inspiration photo", type="filepath", height=320)
                look_btn = gr.Button("Match it with my clothes", variant="primary")
                look_result = gr.HTML()

            with gr.Tab("My wardrobe"):
                gr.Markdown(
                    "Add photos of your clothes. One photo can show several pieces. "
                    "Photos are sent to Google Gemini to be identified, and saved on this computer."
                )
                photos = gr.File(
                    label="Wardrobe photos", file_count="multiple", file_types=["image"], type="filepath",
                )
                add_btn = gr.Button("Add to my wardrobe", variant="primary")
                add_status = gr.Markdown()
                wardrobe_view = gr.HTML()

                with gr.Accordion("Fix or remove an item", open=False):
                    item_picker = gr.Dropdown(label="Item", choices=[])
                    item_name = gr.Textbox(label="Name")
                    item_category = gr.Dropdown(label="Category", choices=list(CATEGORIES), value=None)
                    item_colors = gr.Textbox(label="Colors", placeholder="black, white")
                    item_tags = gr.Textbox(label="Style tags", placeholder="minimal, streetwear")
                    with gr.Row():
                        save_btn = gr.Button("Save changes")
                        remove_btn = gr.Button("Remove from wardrobe", variant="stop")

        # Event handlers
        send_btn.click(
            fn=respond,
            inputs=[msg, chatbot, wardrobe_choice, creativity, agent_state],
            outputs=[msg, chatbot, agent_state],
        )
        msg.submit(
            fn=respond,
            inputs=[msg, chatbot, wardrobe_choice, creativity, agent_state],
            outputs=[msg, chatbot, agent_state],
        )

        gr.on(
            triggers=[occasion_btn.click, occasion.submit],
            fn=on_occasion,
            inputs=[occasion, wardrobe_choice, creativity],
            outputs=occasion_result,
        )

        check_btn.click(
            fn=on_check_item,
            inputs=[new_photo, new_description, wardrobe_choice, creativity],
            outputs=check_result,
        )

        look_btn.click(
            fn=on_match_look,
            inputs=[look_photo, wardrobe_choice, creativity],
            outputs=look_result,
        )

        demo.load(fn=on_load, outputs=[wardrobe_choice, wardrobe_view, item_picker])
        add_btn.click(
            fn=on_add_photos,
            inputs=[photos, wardrobe_choice],
            outputs=[photos, add_status, wardrobe_choice, wardrobe_view, item_picker],
        )
        item_picker.change(
            fn=on_select_item,
            inputs=item_picker,
            outputs=[item_name, item_category, item_colors, item_tags],
        )
        save_btn.click(
            fn=on_save_item,
            inputs=[item_picker, item_name, item_category, item_colors, item_tags],
            outputs=[wardrobe_view, item_picker],
        )
        remove_btn.click(
            fn=on_remove_item, inputs=item_picker, outputs=[wardrobe_view, item_picker],
        )

    return demo


if __name__ == "__main__":
    initialize()
    demo = build_interface()
    demo.launch()
