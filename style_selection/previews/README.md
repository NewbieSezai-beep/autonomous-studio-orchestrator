# Style Selection Previews

Put public-safe preview images here before exposing the style selector.

The selector first looks for Auto1111 LoRA preview files next to the LoRA itself,
such as:

- `/path/to/stable-diffusion/models/Lora/style/Anime_artistic_2.preview.png`
- `/path/to/stable-diffusion/models/Lora/style/Anime_artistic_2.preview.webp`

Use this folder only for manually curated overrides.

File names should use the style slug from `style_selection.previews.style_slug()`, for example:

- `anime-artistic-2.webp`
- `sketch-illustrious.jpg`
- `herrscheragga2025-magnus-st-il-v2.png`

For local development only, set `VESPER_STYLE_SELECTION_ALLOW_COMPLETED_PREVIEWS=1`
to let the UI use past `queue/completed` outputs as temporary examples when no
LoRA preview or curated override exists.
