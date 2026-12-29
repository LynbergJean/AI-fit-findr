# FitFindr

A secondhand fashion shopping assistant powered by semantic search and LLM-based styling. Find thrifted clothing, get outfit suggestions, and generate shareable fit cards — all through a conversational interface.

## Project Structure

```
Fit-Findr/
├── data/
│   ├── listings.json          # 40 mock secondhand listings
│   └── wardrobe_schema.json   # Wardrobe format + example wardrobe
├── utils/
│   └── data_loader.py         # Helper functions for loading data
├── agent.py                   # ReAct-style conversational agent
├── app.py                     # Gradio chat UI
├── cards.py                   # Picture cards for wardrobe items
├── embeddings.py              # Pinecone vector index + semantic search
├── llm.py                     # Shared Gemini setup
├── stylist.py                 # Styling ideas from owned clothes
├── tools.py                   # Agent tools (search, outfit, fit card)
├── vision.py                  # Identifies clothes in photos
├── wardrobe.py                # Saves the user's own wardrobe
├── tests/                     # Offline tests (no API keys needed)
├── planning.md                # Architecture & design decisions
└── requirements.txt           # Python dependencies
```

## Setup

```bash
pip install -r requirements.txt
```

Create a `.env` file with your API keys:
```
GEMINI_API_KEY=your_key_here
PINECONE_API_KEY=your_key_here
```

`GEMINI_MODEL` is optional and switches to another Gemini model (default: `gemini-2.5-flash`).

## Usage

Launch the Gradio chat interface:
```bash
python app.py
```

Or run the agent in CLI mode:
```bash
python agent.py
```

## The Listings Dataset

`data/listings.json` contains 40 mock secondhand listings across categories (tops, bottoms, outerwear, shoes, accessories) and styles (vintage, y2k, grunge, cottagecore, streetwear, and more).

Each listing has: `id`, `title`, `description`, `category`, `style_tags`, `size`, `condition`, `price`, `colors`, `brand`, and `platform`.

## Your Wardrobe

In the **My wardrobe** tab, upload photos of your clothes. Gemini lists each piece it sees with a category, colors and style tags, and you can fix or remove anything it gets wrong. Choose **My wardrobe** under "Style with" to use your own clothes for outfit ideas.

Photos are sent to Google Gemini to be identified. They are saved only on your computer, in `data/my_wardrobe/`, which git ignores. There are no accounts, so anyone using the same running copy shares one wardrobe. Set `FITFINDR_WARDROBE_DIR` to save it somewhere else.

### Wardrobe format

`data/wardrobe_schema.json` defines how a user's existing wardrobe is represented. It includes:

- `schema`: field definitions for a wardrobe item
- `example_wardrobe`: a sample wardrobe with 10 items
- `empty_wardrobe`: a starting template for a new user

## What to Wear

In the **What to wear** tab, describe an occasion ("outdoor wedding in October, semi-formal") to get up to three outfits made only from clothes in the chosen wardrobe, plus a note on anything it lacks. You can also ask in the chat.

## Check a New Item

In the **Check a new item** tab, add a photo or description of something you might buy. You get a verdict on how well it pairs with the chosen wardrobe, outfits to wear it with, and a warning if you already own something similar. You can also ask in the chat by describing the item.

## Match a Look

In the **Match a look** tab, upload a photo of an outfit you like. Each piece in it is paired with the nearest thing in the chosen wardrobe, marked as a close match, similar or a stand-in, or shown as missing if nothing works.

## Creativity

The **Creativity** slider applies to every outfit idea, in the tabs and the chat. 1 keeps to safe, classic combinations and 5 goes for bold, unexpected ones. It never changes the dress code for an occasion or the verdict on a new item.

## Tests

```bash
python -m pytest
```

## How It Works

1. User describes what they're looking for in natural language
2. The agent uses semantic search (sentence-transformers + Pinecone) to find matching listings
3. On request, it pairs finds with the user's wardrobe for outfit suggestions (via Gemini)
4. It can generate shareable social media captions for the styled outfit
