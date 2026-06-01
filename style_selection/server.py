from __future__ import annotations

import argparse
import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote_plus

from artist.adapter import list_style_loras
from dispatcher.config import QUEUE_DIR

from .selection import apply_style_selection, find_job_by_token
from .previews import mime_type, preview_for_style, preview_path, style_slug


def _style_names_for_job(job: dict) -> list[str]:
    options = job.get("generation_options") if isinstance(job.get("generation_options"), dict) else {}
    avoid = {str(name).casefold() for name in options.get("avoid_style_lora_names", []) if str(name).strip()} if isinstance(options.get("avoid_style_lora_names"), list) else set()
    return [lora.name for lora in list_style_loras() if lora.name.casefold() not in avoid]


def _render_page(token: str, *, queue_dir: Path, message: str | None = None, error: str | None = None) -> bytes:
    found = find_job_by_token(token, queue_dir=queue_dir)
    if found is None:
        body = "<main><h1>Style link expired</h1><p>This style selection link is no longer active.</p></main>"
        return _html("Choose style", body)
    _, job = found
    selection = job.get("style_selection") if isinstance(job.get("style_selection"), dict) else {}
    selected = str(selection.get("selected_style_lora") or "")
    styles = _style_names_for_job(job)
    brief = ""
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    sanitized = payload.get("sanitized_brief") if isinstance(payload.get("sanitized_brief"), dict) else {}
    for key in ("dynamic_context", "summary"):
        if sanitized.get(key):
            brief = str(sanitized[key])
            break

    cards = []
    for name in styles:
        safe_name = html.escape(name)
        preview = preview_for_style(name, queue_dir=queue_dir)
        preview_html = (
            f'<img src="{html.escape(preview.url or "")}" alt="{safe_name} preview" loading="lazy">'
            if preview.url
            else f'<div class="preview-missing"><span>{html.escape(_style_initials(name))}</span></div>'
        )
        source_label = {
            "approved": "Preview",
            "lora": "LoRA preview",
            "completed": "Local sample",
            "missing": "Preview pending",
        }.get(preview.source, "Preview")
        active = " selected" if name == selected else ""
        cards.append(
            f"""
            <button class="style-card{active}" name="style" value="{safe_name}">
              <span class="preview">{preview_html}</span>
              <span class="style-meta">
                <span class="style-name">{safe_name}</span>
                <span class="style-source">{html.escape(source_label)}</span>
              </span>
            </button>
            """
        )
    notice = f"<p class='ok'>{html.escape(message)}</p>" if message else ""
    problem = f"<p class='error'>{html.escape(error)}</p>" if error else ""
    selected_text = f"<p class='ok'>Selected: {html.escape(selected)}</p>" if selected else ""
    body = f"""
      <main>
        <section class="intro">
          <p class="eyebrow">Instagram Studio</p>
          <h1>Choose a visual style</h1>
          <p class="brief">{html.escape(brief[:400])}</p>
          {notice}
          {problem}
          {selected_text}
        </section>
        <form method="post" class="grid">
          {''.join(cards)}
        </form>
      </main>
    """
    return _html("Choose style", body)


def _style_initials(name: str) -> str:
    parts = [part for part in re_split_style_name(name) if part]
    if not parts:
        return "ST"
    return "".join(part[:1].upper() for part in parts[:2])


def re_split_style_name(name: str) -> list[str]:
    return [part for part in re.split(r"[^A-Za-z0-9]+", str(name or "")) if part]


def _html(title: str, body: str) -> bytes:
    page = f"""<!doctype html>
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
      --danger: #ff7c7c;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; min-height: 100vh; background: var(--bg); color: var(--text); }}
    main {{ width: min(980px, calc(100vw - 32px)); margin: 0 auto; padding: 32px 0 48px; }}
    .intro {{ padding: 8px 0 24px; }}
    .eyebrow {{ margin: 0 0 8px; color: var(--accent); font-size: 13px; text-transform: uppercase; letter-spacing: 0; }}
    h1 {{ margin: 0 0 12px; font-size: 34px; line-height: 1.1; }}
    .brief {{ margin: 0; max-width: 720px; color: var(--muted); line-height: 1.5; }}
    .ok {{ color: #8ee8b0; }}
    .error {{ color: var(--danger); }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }}
    .style-card {{
      min-height: 252px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel);
      color: var(--text);
      text-align: left;
      padding: 0;
      cursor: pointer;
      font: inherit;
      line-height: 1.25;
      overflow-wrap: anywhere;
      overflow: hidden;
      display: grid;
      grid-template-rows: 1fr auto;
    }}
    .style-card:hover, .style-card:focus {{ border-color: var(--accent); background: var(--panel-strong); outline: none; }}
    .style-card.selected {{ border-color: #8ee8b0; }}
    .preview {{
      display: block;
      width: 100%;
      aspect-ratio: 4 / 5;
      background: #0b0c0f;
      overflow: hidden;
    }}
    .preview img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
    }}
    .preview-missing {{
      width: 100%;
      height: 100%;
      display: grid;
      place-items: center;
      background: linear-gradient(135deg, #242936, #121319 58%, #3a3030);
      color: #d8b35d;
      font-size: 30px;
      font-weight: 700;
    }}
    .style-meta {{ display: grid; gap: 5px; padding: 12px; }}
    .style-name {{ font-size: 14px; line-height: 1.25; overflow-wrap: anywhere; }}
    .style-source {{ color: var(--muted); font-size: 12px; }}
  </style>
</head>
<body>
{body}
</body>
</html>"""
    return page.encode("utf-8")


class StyleSelectionHandler(BaseHTTPRequestHandler):
    queue_dir = QUEUE_DIR

    def _send(self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, b'{"ok":true}', "application/json")
            return
        if self.path == "/api/styles":
            styles = []
            for lora in list_style_loras():
                preview = preview_for_style(lora.name, queue_dir=self.queue_dir)
                styles.append({"name": lora.name, "preview_url": preview.url, "preview_source": preview.source})
            self._send(200, json.dumps({"styles": styles}, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if self.path.startswith("/preview/"):
            slug = unquote_plus(self.path.split("/preview/", 1)[1].split("?", 1)[0])
            style_name = self._style_name_from_slug(slug)
            if not style_name:
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            path, _source = preview_path(style_name, queue_dir=self.queue_dir)
            if path is None:
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            self._send(200, path.read_bytes(), mime_type(path))
            return
        if self.path.startswith("/select/"):
            token = unquote_plus(self.path.split("/select/", 1)[1].split("?", 1)[0])
            self._send(200, _render_page(token, queue_dir=self.queue_dir))
            return
        self._send(404, _html("Not found", "<main><h1>Not found</h1></main>"))

    def _style_name_from_slug(self, slug: str) -> str | None:
        wanted = str(slug or "").strip()
        for lora in list_style_loras():
            if style_slug(lora.name) == wanted:
                return lora.name
        return None

    def do_POST(self) -> None:
        if not self.path.startswith("/select/"):
            self._send(404, _html("Not found", "<main><h1>Not found</h1></main>"))
            return
        token = unquote_plus(self.path.split("/select/", 1)[1].split("?", 1)[0])
        length = int(self.headers.get("Content-Length") or "0")
        form = parse_qs(self.rfile.read(length).decode("utf-8"))
        style = str((form.get("style") or [""])[0])
        try:
            apply_style_selection(token, style, queue_dir=self.queue_dir)
        except Exception as exc:
            self._send(400, _render_page(token, queue_dir=self.queue_dir, error=str(exc)))
            return
        self._send(200, _render_page(token, queue_dir=self.queue_dir, message="Style saved. You can close this page."))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Instagram Studio style selection web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--queue-dir", default=str(QUEUE_DIR))
    args = parser.parse_args()

    StyleSelectionHandler.queue_dir = Path(args.queue_dir)
    server = ThreadingHTTPServer((args.host, args.port), StyleSelectionHandler)
    print(f"style_selection listening on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
