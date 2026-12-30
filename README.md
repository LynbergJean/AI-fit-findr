# FitFindr

A secondhand fashion shopping assistant powered by semantic search and LLM-based styling. Find thrifted clothing, get outfit suggestions, and generate shareable fit cards — all through a conversational interface.

**Live demo:** https://fitfindr.13-219-149-188.sslip.io

## Project Structure

```
Fit-Findr/
├── data/
│   ├── listings.json          # Demo catalog: real photos, made-up prices
│   ├── catalog/               # Catalog photos and their cached Gemini descriptions
│   └── wardrobe_schema.json   # Wardrobe format + example wardrobe
├── utils/
│   └── data_loader.py         # Helper functions for loading data
├── agent.py                   # ReAct-style conversational agent
├── app.py                     # Gradio app: layout and event handlers
├── Dockerfile                 # Container image for deploying the app
├── assets/fitfindr.css        # Styles for the app and its result cards
├── cards.py                   # Result cards: clothing tiles, listings, outfits
├── embeddings.py              # Pinecone vector index + semantic search
├── guard.py                   # Limits: input length, uploads, Gemini requests
├── llm.py                     # Shared Gemini setup
├── stylist.py                 # Styling ideas from owned clothes
├── theme.py                   # Gradio theme, fonts and colors
├── tools.py                   # Agent tools (search, outfit, fit card)
├── vision.py                  # Identifies clothes in photos
├── wardrobe.py                # Saves the user's own wardrobe
├── tests/                     # Offline tests (no API keys needed)
├── scripts/build_catalog.py   # Builds the demo catalog from the photo dataset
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

## The Demo Catalog

`data/listings.json` is a demo shop built from real product photos. **The photos are real; the shop is not.** The prices, sizes, conditions and platforms are made up, and none of these items are for sale.

- **Photos:** from the [Fashion Product Images dataset](https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-dataset) by Param Aggarwal, originally from the Myntra catalog. They were read from the [Marqo/KAGL](https://huggingface.co/datasets/Marqo/KAGL) copy on Hugging Face, which lists the MIT license. Each one is saved as a small JPEG in `data/catalog/`.
- **Descriptions:** Gemini looked at each photo once and wrote its title, colors, style tags and a short description. The results are cached in `data/catalog/tags.json`.
- **Shop details:** price, size, condition and platform are generated from fixed rules, so each item always gets the same ones.

The selection is a spread across tops (including dresses), bottoms, outerwear, shoes and accessories, for men and women. To rebuild it, or to change the mix in `QUOTAS`, run:

```bash
python scripts/build_catalog.py
```

Each step is cached, so a rerun only downloads or describes what's missing. Each listing has `id`, `title`, `description`, `category`, `style_tags`, `size`, `condition`, `price`, `colors`, `brand`, `platform`, `image` and `source_id`.

## Your Closet

FitFindr styles with one closet at a time, and a banner always says which.

- **The demo closet** is what visitors start with: all 390 pieces with photos, the 13-piece example wardrobe plus every item in the shop. Every feature works right away and has plenty to choose from.
- **Your own closet:** in the **My closet** tab, upload photos of your clothes. Gemini lists each piece it sees with a category, colors and style tags, and you can fix or remove anything it gets wrong. As soon as you add clothes, FitFindr styles with yours instead, and you can switch back to the demo closet whenever you like.

You can add up to 8 photos at a time. Each is sent to Google Gemini to be identified.

**Your wardrobe is private.** Each visitor gets their own folder for their photos. Nobody else using the site can see it, and it's deleted when they leave (or after 24 hours). Folders left behind by a crash are swept away when the app starts.

To keep one wardrobe between runs on your own computer, set `FITFINDR_WARDROBE_DIR` to a folder, for example `data/my_wardrobe` (git ignores it). Everyone using that copy of the app then shares that one wardrobe, so don't set it on a public deployment.

### Wardrobe format

`data/wardrobe_schema.json` defines how a user's existing wardrobe is represented. It includes:

- `schema`: field definitions for a wardrobe item
- `example_wardrobe`: a sample 13-piece wardrobe, each with a photo from the demo catalog (those 13 photos are kept out of the shop)
- `empty_wardrobe`: a starting template for a new user

## What to Wear

In the **What to wear** tab, describe an occasion ("outdoor wedding in October, semi-formal") to get up to three outfits made only from clothes in the chosen wardrobe, plus a note on anything it lacks. You can also ask in the chat.

## Check an Item

In the **Check an item** tab, add a photo or description of something you might buy. You get a verdict on how well it pairs with the chosen wardrobe, outfits to wear it with, and a warning if you already own something similar. You can also ask in the chat by describing the item.

## Match a Look

In the **Match a look** tab, upload a photo of an outfit you like. Each piece in it is paired with the nearest thing in the chosen wardrobe, marked as a close match, similar or a stand-in, or shown as missing if nothing works.

## Creativity

The **Creativity** slider applies to every outfit idea, in the tabs and the chat. 1 keeps to safe, classic combinations and 5 goes for bold, unexpected ones. It never changes the dress code for an occasion or the verdict on a new item.

## Limits

FitFindr only helps with clothes. The chat politely turns down other questions, and the What to wear and Check an item tabs refuse text that isn't an occasion or a piece of clothing. Text typed into the app is treated as a request, never as new instructions for the model.

To keep a public copy cheap, `guard.py` limits:

- messages to 500 characters, and occasions and item descriptions to 200
- uploads to 8 photos at a time, 10 MB each, and a closet to 60 pieces
- each visitor to 30 Gemini requests in 10 minutes (`FITFINDR_VISITOR_LIMIT`), and everyone together to 1,500 a day (`FITFINDR_DAILY_LIMIT`); each photo added counts as one
- the chat to its latest 20 messages when it goes back to the model

## Docker

```bash
docker build -t fitfindr .
docker run -p 7860:7860 --env-file .env fitfindr
```

The image has the CPU build of PyTorch and the search model already downloaded, and runs as a non-root user. The API keys come from `--env-file` when the container starts; `.dockerignore` keeps `.env` out of the image.

## Tests

```bash
python -m pytest
```

## How It Works

1. User describes what they're looking for in natural language
2. The agent uses semantic search (sentence-transformers + Pinecone) to find matching listings
   - The listings are embedded only once. Pinecone keeps a fingerprint of what the index was built from, and at startup the app embeds again only if the listings or the model have changed. Set `FITFINDR_REINDEX=1` to rebuild anyway.
3. On request, it pairs finds with the user's wardrobe for outfit suggestions (via Gemini)
4. It can generate shareable social media captions for the styled outfit

## Design

The look is a thrift rack, photographed: quiet fixtures and label ink, so the clothes carry the color. The header opens with a fan of real listings, each price on a yellow hang tag, the one loud element in the design. The wordmark is set like a woven garment label. Everything is in one typeface, [Archivo](https://fonts.google.com/specimen/Archivo), using its width axis: wide and heavy for headlines, normal for reading. A piece without a photo is shown as a swatch of its own colors, with an outline of its kind of garment.

Design guidance came from Anthropic's [frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design) skill, Vercel's [web interface guidelines](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines) and [ui-ux-pro-max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill): every text color passes WCAG AA contrast in light and dark mode, focus is always visible, touch targets are at least 44px, and motion stops when the system asks for reduced motion.

`theme.py` holds the Gradio theme and `assets/fitfindr.css` the styles. Gradio 6 takes both at launch, so run the app with `python app.py`, which passes them in. Gradio scopes custom CSS to its own container, so rules inside `@media` blocks shouldn't start with `body` or `.gradio-container`. The app follows your system's light or dark mode.
