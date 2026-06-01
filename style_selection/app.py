from __future__ import annotations

import html
import os
import re
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from artist.adapter import list_style_loras
from dispatcher.config import QUEUE_DIR

from .bridge import bridge_db_path, complete_selection, init_db, styles_for_request, verify_request
from .previews import mime_type, preview_path, style_slug

app = FastAPI(title="Vesper Style Selection")
INITIAL_PREVIEW_COUNT_ENV = "VESPER_STYLE_SELECTION_INITIAL_PREVIEW_COUNT"


def _initial_preview_count() -> int:
    try:
        return max(0, int(os.environ.get(INITIAL_PREVIEW_COUNT_ENV, "8")))
    except ValueError:
        return 8


@app.on_event("startup")
def _startup() -> None:
    init_db()


def _style_initials(name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", str(name or "")) if part]
    return ("".join(part[:1].upper() for part in parts[:2]) or "ST")


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #101114;
      --panel: #181a20;
      --panel-strong: #222632;
      --text: #f3f0e8;
      --muted: #a9adba;
      --line: #303441;
      --accent: #d8b35d;
      --ok: #8ee8b0;
      --danger: #ff7c7c;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; min-height: 100vh; background: var(--bg); color: var(--text); }}
    main {{ width: min(1040px, calc(100vw - 28px)); margin: 0 auto; padding: 28px 0 96px; }}
    .intro {{ padding: 8px 0 22px; }}
    .eyebrow {{ margin: 0 0 8px; color: var(--accent); font-size: 13px; text-transform: uppercase; letter-spacing: 0; }}
    h1 {{ margin: 0 0 10px; font-size: 34px; line-height: 1.1; }}
    .muted {{ margin: 0; max-width: 720px; color: var(--muted); line-height: 1.45; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }}
    .style-card {{
      min-height: 252px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel);
      color: var(--text); text-align: left; padding: 0; cursor: pointer; font: inherit; line-height: 1.25;
      overflow-wrap: anywhere; overflow: hidden; display: grid; grid-template-rows: 1fr auto;
    }}
    .style-card:hover, .style-card:focus {{ border-color: var(--accent); background: var(--panel-strong); outline: none; }}
    .style-card.selected {{ border-color: var(--ok); box-shadow: 0 0 0 2px rgba(142, 232, 176, 0.22); }}
    .preview {{ display: block; width: 100%; aspect-ratio: 4 / 5; background: #0b0c0f; overflow: hidden; }}
    .preview img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
    .preview-missing {{
      width: 100%; height: 100%; display: grid; place-items: center;
      background: linear-gradient(135deg, #242936, #121319 58%, #3a3030);
      color: var(--accent); font-size: 30px; font-weight: 700;
    }}
    .style-meta {{ display: grid; gap: 5px; padding: 12px; }}
    .style-name {{ font-size: 14px; line-height: 1.25; overflow-wrap: anywhere; }}
    .style-source {{ color: var(--muted); font-size: 12px; }}
    .confirm {{
      position: fixed; left: 0; right: 0; bottom: 0; border-top: 1px solid var(--line);
      background: rgba(16, 17, 20, 0.94); backdrop-filter: blur(10px);
    }}
    .confirm-inner {{
      width: min(1040px, calc(100vw - 28px)); margin: 0 auto; min-height: 76px;
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
    }}
    .selected-label {{ color: var(--muted); overflow-wrap: anywhere; }}
    .selected-label strong {{ color: var(--text); }}
    button.final {{
      border: 0; border-radius: 8px; background: var(--accent); color: #171410;
      padding: 13px 18px; font: inherit; font-weight: 700; cursor: pointer; min-width: 152px;
    }}
    button.final:disabled {{ opacity: 0.42; cursor: not-allowed; }}
    .center {{ min-height: 72vh; display: grid; place-content: center; text-align: center; gap: 10px; }}
    .ok {{ color: var(--ok); }}
    .error {{ color: var(--danger); }}
    @media (max-width: 560px) {{
      h1 {{ font-size: 28px; }}
      .grid {{ grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }}
      .style-card {{ min-height: 226px; }}
      .confirm-inner {{ min-height: 92px; align-items: stretch; flex-direction: column; justify-content: center; }}
      button.final {{ width: 100%; }}
    }}
  </style>
</head>
<body>
{body}
</body>
</html>"""
    )


def _inactive_page(status: str) -> HTMLResponse:
    messages = {
        "completed": ("Style Already Selected", "This one-time link has already been used."),
        "expired": ("Style Link Expired", "This link expired because no style was selected in time."),
        "cancelled": ("Style Link Cancelled", "This request is no longer active."),
        "bad_secret": ("Invalid Link", "This style selection link is not valid."),
        "not_found": ("Invalid Link", "This style selection link is not valid."),
    }
    title, copy = messages.get(status, ("Inactive Link", "This style selection link is no longer active."))
    return _page(title, f"<main class='center'><p class='eyebrow'>Instagram Studio</p><h1>{html.escape(title)}</h1><p class='muted'>{html.escape(copy)}</p></main>")


def _selector_page(request_id: str, secret: str, styles: list[dict], error: str | None = None) -> HTMLResponse:
    cards = []
    initial_preview_count = _initial_preview_count()
    for index, style in enumerate(styles):
        name = str(style["name"])
        safe_name = html.escape(name)
        preview_url = style.get("preview_url")
        if preview_url:
            safe_preview_url = html.escape(str(preview_url))
            loading = "eager" if index < initial_preview_count else "lazy"
            src_attr = f'src="{safe_preview_url}"' if index < initial_preview_count else f'data-src="{safe_preview_url}"'
            preview = f'<img {src_attr} alt="{safe_name} preview" loading="{loading}" decoding="async" width="320" height="400">'
        else:
            preview = f'<div class="preview-missing"><span>{html.escape(_style_initials(name))}</span></div>'
        source_label = {"lora": "LoRA preview", "approved": "Preview", "completed": "Local sample", "missing": "Preview pending"}.get(str(style.get("preview_source")), "Preview")
        cards.append(
            f"""
            <button class="style-card" type="button" data-style="{safe_name}">
              <span class="preview">{preview}</span>
              <span class="style-meta">
                <span class="style-name">{safe_name}</span>
                <span class="style-source">{html.escape(source_label)}</span>
              </span>
            </button>
            """
        )
    error_html = f"<p class='error'>{html.escape(error)}</p>" if error else ""
    action = f"/style/{html.escape(request_id)}?secret={html.escape(secret)}"
    body = f"""
    <main>
      <section class="intro">
        <p class="eyebrow">Instagram Studio</p>
        <h1>Choose a visual style</h1>
        <p class="muted">Pick one style, then confirm. The link can be used only once.</p>
        {error_html}
      </section>
      <section class="grid">{''.join(cards)}</section>
    </main>
    <form class="confirm" method="post" action="{action}">
      <input id="selected-style" type="hidden" name="style" value="">
      <div class="confirm-inner">
        <div class="selected-label">Selected style: <strong id="selected-label">None</strong></div>
        <button id="final-button" class="final" type="submit" disabled>Use This Style</button>
      </div>
    </form>
    <script>
      const cards = Array.from(document.querySelectorAll('.style-card'));
      const input = document.getElementById('selected-style');
      const label = document.getElementById('selected-label');
      const button = document.getElementById('final-button');
      cards.forEach(card => {{
        card.addEventListener('click', () => {{
          cards.forEach(item => item.classList.remove('selected'));
          card.classList.add('selected');
          input.value = card.dataset.style;
          label.textContent = card.dataset.style;
          button.disabled = false;
        }});
      }});
      const lazyImages = Array.from(document.querySelectorAll('img[data-src]'));
      const loadImage = img => {{
        if (!img.dataset.src) return;
        img.src = img.dataset.src;
        img.removeAttribute('data-src');
      }};
      if ('IntersectionObserver' in window) {{
        const observer = new IntersectionObserver(entries => {{
          entries.forEach(entry => {{
            if (!entry.isIntersecting) return;
            loadImage(entry.target);
            observer.unobserve(entry.target);
          }});
        }}, {{ rootMargin: '640px 0px' }});
        lazyImages.forEach(img => observer.observe(img));
      }} else {{
        lazyImages.forEach(loadImage);
      }}
    </script>
    """
    return _page("Choose style", body)


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/style/{request_id}", response_class=HTMLResponse)
def select_style(request_id: str, secret: str = Query(...)) -> HTMLResponse:
    styles, record, error = styles_for_request(request_id, secret, db_path=bridge_db_path(), queue_dir=QUEUE_DIR)
    if error is not None:
        return _inactive_page(error)
    return _selector_page(request_id, secret, styles)


@app.post("/style/{request_id}", response_class=HTMLResponse)
async def submit_style(request: Request, request_id: str, secret: str = Query(...)) -> HTMLResponse:
    from urllib.parse import parse_qs

    body = (await request.body()).decode("utf-8")
    style = str((parse_qs(body).get("style") or [""])[0])
    record, error = complete_selection(request_id, secret, style, db_path=bridge_db_path(), queue_dir=QUEUE_DIR)
    if error is not None:
        if error in {"completed", "expired", "cancelled", "bad_secret", "not_found", "inactive"}:
            return _inactive_page(error)
        styles, _record, _style_error = styles_for_request(request_id, secret, db_path=bridge_db_path(), queue_dir=QUEUE_DIR)
        return _selector_page(request_id, secret, styles, error="This style could not be selected. Please choose another style.")
    selected = html.escape(str((record or {}).get("selected_style") or style))
    return _page("Style selected", f"<main class='center'><p class='eyebrow'>Instagram Studio</p><h1 class='ok'>Style Selected</h1><p class='muted'>Selected style: <strong>{selected}</strong></p><p class='muted'>This one-time link is now inactive.</p></main>")


@app.get("/select/{request_id}", response_class=HTMLResponse)
def legacy_select_style(request_id: str, secret: str = Query(...)) -> HTMLResponse:
    return select_style(request_id, secret)


@app.post("/select/{request_id}", response_class=HTMLResponse)
async def legacy_submit_style(request: Request, request_id: str, secret: str = Query(...)) -> HTMLResponse:
    return await submit_style(request, request_id, secret)


@app.get("/preview/{slug}")
def preview(slug: str) -> FileResponse:
    style_name = None
    for lora in list_style_loras():
        if style_slug(lora.name) == slug:
            style_name = lora.name
            break
    if style_name is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    path, _source = preview_path(style_name, queue_dir=QUEUE_DIR)
    if path is None:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return FileResponse(
        Path(path),
        media_type=mime_type(Path(path)),
        headers={"Cache-Control": "public, max-age=86400"},
    )
