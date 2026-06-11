"""Send one turn to the HOSTED person8 service and render a card-style trace.

The live counterpart of run_mission.py (which drives a local InMemoryRunner).
Sessions persist server-side, so multi-turn flows (the onboarding interview)
are driven by calling this repeatedly with the same --session.

Rendering: every tool/skill execution gets an explicit banner card; the
grounding callback's `grounding_summary` state delta becomes a "context from
preamble" card (which entities/evidence the agent was given); and KB writes
are accumulated into a final "knowledge graph changes" card. With `--sse`,
`streaming: true` enables token-level text (typewriter) via ADK partial events.
Stdlib only — the demo recorder runs this with plain python3.

Usage:
    python scripts/live_turn.py --session demo1 "hi"
    python scripts/live_turn.py --session demo1 --sse "next message"
"""
from __future__ import annotations

import argparse
import itertools
import json
import shutil
import sys
import textwrap
import threading
import urllib.error
import urllib.request

DEFAULT_BASE = "https://person8-831301563577.us-central1.run.app"
APP, USER = "person8", "demo"

# ── palette (dark terminal · run-green accent · slate dims) ────────────────
GREEN, CYAN, MAGENTA, YELLOW, RED = "\033[92m", "\033[36m", "\033[35m", "\033[33m", "\033[91m"
DIM, BOLD, RESET = "\033[2m", "\033[1m", "\033[0m"

SKILL_SUMMARY_KEYS = {  # tools whose results mutate the knowledge graph
    "record_finding", "update_person", "enrich", "ingest_documents",
    "commit_schema", "remember_about_user",
}


def paint(code: str, s: str, color: bool) -> str:
    return f"{code}{s}{RESET}" if color else s


# ─────────────────────────────────────────────────────────────────────────────
# Pure core: event classification (unit-tested offline)
# ─────────────────────────────────────────────────────────────────────────────

def iter_sse_events(lines):
    """Yield event dicts from an SSE stream's 'data: {...}' lines (pure)."""
    for raw in lines:
        line = (raw.decode() if isinstance(raw, bytes) else raw).strip()
        if line.startswith("data: "):
            try:
                yield json.loads(line[len("data: "):])
            except json.JSONDecodeError:  # keep-alives / sentinels end no stream
                continue


def stream_text_chunk(event: dict) -> str | None:
    """Extract assistant text from a streaming/final event; None if not plain text."""
    parts = (event.get("content") or {}).get("parts") or []
    if any("functionCall" in p or "functionResponse" in p for p in parts):
        return None
    text = "".join(
        p.get("text") or ""
        for p in parts
        if p.get("text") and not p.get("thought")
    )
    return text or None


def classify_event(event: dict) -> list[dict]:
    """Turn one ADK event into renderable items (pure).

    Kinds: grounding (from the grounding_summary state delta), skill_call,
    skill_result, thought, text, error.

    Partial text chunks (event.partial=True) are omitted — the TurnRenderer
    prints those incrementally for a typewriter effect.
    """
    items: list[dict] = []
    is_partial = bool(event.get("partial"))
    actions = event.get("actions") or {}
    delta = actions.get("stateDelta") or actions.get("state_delta") or {}
    summary = delta.get("grounding_summary")
    if isinstance(summary, dict):
        items.append({"kind": "grounding", "summary": summary})
    for p in (event.get("content") or {}).get("parts") or []:
        if "functionCall" in p:
            fc = p["functionCall"]
            items.append({"kind": "skill_call", "name": fc.get("name", ""),
                          "args": fc.get("args") or {}})
        elif "functionResponse" in p:
            fr = p["functionResponse"]
            items.append({"kind": "skill_result", "name": fr.get("name", ""),
                          "response": fr.get("response") or {}})
        elif p.get("thought") and p.get("text"):
            items.append({"kind": "thought", "text": p["text"]})
        elif p.get("text") and not is_partial:
            items.append({"kind": "text", "text": p["text"]})
    if event.get("errorMessage"):
        items.append({"kind": "error", "text": str(event["errorMessage"])})
    return items


def summarize_result(name: str, response: dict) -> str:
    """One-line, human summary of a tool result (pure)."""
    if response.get("status") == "error":
        return f"error: {response.get('error_message', 'unknown')}"
    if name == "record_finding":
        bits = [f"op={response.get('op', '?')}"]
        if response.get("finding_id"):
            bits.append(f"finding {response['finding_id']}")
        if response.get("invalidated"):
            bits.append(f"invalidated {len(response['invalidated'])}")
        return " · ".join(bits)
    if name == "enrich":
        return response.get("op_summary") or f"enriched={response.get('enriched')} ({response.get('reason')})"
    if name == "ingest_documents":
        return (f"{response.get('indexed', 0)} indexed · "
                f"{response.get('skipped', 0)} skipped → {response.get('index', '?')}")
    if name == "orient":
        return (f"coverage {response.get('coverage', '?')} · "
                f"{len(response.get('hit_ids', []))} hits · "
                f"{len(response.get('prior_findings', []))} prior findings")
    if name == "scan_directories":
        files = sum((response.get("file_summary") or {}).values())
        return f"{files} files · {len(response.get('git_repos', []))} repos scanned"
    if name == "initialize":
        conf = response.get("confidence")
        conf_s = f"{conf:.2f}" if isinstance(conf, (int, float)) else "?"
        return f"schema proposed · confidence {conf_s} · converged={response.get('converged')}"
    if name == "commit_schema":
        s = response.get("schema") or {}
        return f"schema '{s.get('kb', '?')}' v{s.get('version', '?')} committed"
    if name == "update_person":
        return "profile updated"
    if name == "remember_about_user":
        keys = ", ".join((response.get("remembered") or {}).keys())
        return f"remembered {keys}" if keys else "remembered"
    if name == "validate_action":
        return "action anchored to evidence"
    if name == "export_pack":
        return "context pack exported"
    return json.dumps(response)[:140]


# ─────────────────────────────────────────────────────────────────────────────
# Pure core: knowledge-graph change accumulation (unit-tested offline)
# ─────────────────────────────────────────────────────────────────────────────

def empty_changes() -> dict:
    return {"added": [], "updated": [], "invalidated": [], "noop": 0,
            "profiles": [], "ingested": 0, "schema": None, "learned": [],
            "memory": []}


def apply_change(changes: dict, name: str, response: dict, args: dict | None = None) -> dict:
    """Fold one tool result into the per-run KB change set (pure, in place)."""
    if response.get("status") != "success":
        return changes
    if name == "record_finding":
        op, fid = response.get("op"), response.get("finding_id")
        if fid and op == "UPDATE":
            changes["updated"].append(fid)
        elif fid:  # ADD, and DELETE's recency-wins replacement
            changes["added"].append(fid)
        elif op == "NOOP":
            changes["noop"] += 1
        changes["invalidated"].extend(response.get("invalidated") or [])
    elif name == "enrich":
        changes["learned"].extend(response.get("learned") or [])
    elif name == "update_person":
        person = (args or {}).get("person", "")
        changes["profiles"].append(person or "(unnamed)")
    elif name == "ingest_documents":
        changes["ingested"] += int(response.get("indexed") or 0)
    elif name == "commit_schema":
        s = response.get("schema") or {}
        changes["schema"] = f"{s.get('kb', '?')} v{s.get('version', '?')}"
    elif name == "remember_about_user":
        changes["memory"].extend((response.get("remembered") or {}).keys())
    return changes


def changes_rows(changes: dict) -> list[tuple[str, str]]:
    """Render the change set to (label, value) rows; [] = graph unchanged (pure)."""
    rows: list[tuple[str, str]] = []
    if changes["added"]:
        rows.append(("findings +", f"{len(changes['added'])} added: " + " · ".join(changes["added"])))
    if changes["updated"]:
        rows.append(("findings ~", f"{len(changes['updated'])} merged: " + " · ".join(changes["updated"])))
    if changes["invalidated"]:
        rows.append(("invalidated", f"{len(changes['invalidated'])} superseded: " + " · ".join(changes["invalidated"])))
    if changes["learned"]:
        rows.append(("learned", f"{len(changes['learned'])} online: " + " · ".join(changes["learned"])))
    if changes["profiles"]:
        rows.append(("profiles", " · ".join(dict.fromkeys(changes["profiles"]))))
    if changes["ingested"]:
        rows.append(("documents", f"{changes['ingested']} ingested"))
    if changes["schema"]:
        rows.append(("schema", changes["schema"]))
    if changes["memory"]:
        rows.append(("user memory", " · ".join(dict.fromkeys(changes["memory"]))))
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# Pure core: card rendering (unit-tested offline)
# ─────────────────────────────────────────────────────────────────────────────

def _fit(s: str, width: int) -> str:
    return s if len(s) <= width else s[: max(width - 1, 0)] + "…"


def card(title: str, rows: list[tuple[str, str]], *, width: int = 64,
         color: bool = False, code: str = GREEN) -> list[str]:
    """Rounded card: colored border + title, plain rows of label/value (pure)."""
    inner = width - 4  # '│ ' + ' │'
    label_w = min(max((len(l) for l, _ in rows), default=0), 12)
    title = _fit(title, width - 5)  # keep the closing ╮ even for long titles
    top = f"╭─ {title} " + "─" * max(width - len(title) - 5, 0) + "╮"
    lines = [paint(code, top, color)]
    for label, value in rows:
        body = f"{label:<{label_w}}  {value}" if label else value
        row = f"│ {_fit(body, inner):<{inner}} │"
        if color:
            row = f"{code}│{RESET} {_fit(body, inner):<{inner}} {code}│{RESET}"
        lines.append(row)
    lines.append(paint(code, "╰" + "─" * (width - 2) + "╯", color))
    return lines


def render_skill_banner(name: str, args: dict, *, width: int = 64,
                        color: bool = False) -> list[str]:
    """The explicit 'a skill was executed' banner (pure)."""
    rows = [(str(k), str(v)) for k, v in args.items()]
    return card(f"◆ SKILL · {name}", rows, width=width, color=color, code=GREEN)


def render_grounding_card(summary: dict, *, width: int = 64,
                          color: bool = False) -> list[str]:
    """The 'context collected from the preamble' card, entities listed (pure)."""
    rows: list[tuple[str, str]] = []
    if summary.get("entities"):
        rows.append(("entities", " · ".join(summary["entities"])))
    if summary.get("evidence"):
        rows.append(("evidence", " · ".join(
            f"[{e.get('id', '')}] {e.get('title', '')}".strip() for e in summary["evidence"])))
    if summary.get("prior_findings"):
        rows.append(("prior", " · ".join(
            f"[{f.get('id', '')}] {f.get('title', '')}".strip() for f in summary["prior_findings"])))
    if summary.get("schema_node_types"):
        rows.append(("schema", " · ".join(summary["schema_node_types"])))
    if summary.get("enrichment_hint"):
        rows.append(("enrichment", "gap flagged — agent may research online"))
    if not rows:
        rows = [("", "nothing collected — the KB is empty (cold start)")]
    title = f"◉ CONTEXT FROM PREAMBLE · coverage: {summary.get('coverage', '?')}"
    return card(title, rows, width=width, color=color, code=CYAN)


def render_changes_card(changes: dict, *, width: int = 64,
                        color: bool = False) -> list[str]:
    """End-of-run graph diff; a dim one-liner when nothing changed (pure)."""
    rows = changes_rows(changes)
    if not rows:
        return [paint(DIM, "  ▲ knowledge graph unchanged this run", color)]
    return card("▲ KNOWLEDGE GRAPH CHANGED", rows, width=width, color=color, code=MAGENTA)


def render_result_line(name: str, response: dict, *, color: bool = False) -> str:
    ok = response.get("status") != "error"
    mark = paint(GREEN, "✓", color) if ok else paint(RED, "✗", color)
    return f"  ⎿ {mark} {paint(DIM, summarize_result(name, response), color)}"


def render_text_block(text: str, *, width: int = 64, color: bool = False) -> list[str]:
    """Final assistant text: ⏺ bullet, wrapped + indented (pure)."""
    lines: list[str] = [""]
    first = True
    for para in text.splitlines() or [""]:
        wrapped = textwrap.wrap(para, width=width - 2) or [""]
        for w in wrapped:
            prefix = "⏺ " if first else "  "
            lines.append(prefix + paint(BOLD, w, color) if w else prefix.rstrip())
            first = False
    return lines


# ─────────────────────────────────────────────────────────────────────────────
# Shell: spinner + turn orchestration (thin IO, not unit-tested)
# ─────────────────────────────────────────────────────────────────────────────

class Spinner:
    """Braille spinner on stdout while waiting for the next SSE event."""

    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.label = "thinking"

    def start(self, label: str = "thinking") -> None:
        if not self.enabled:
            return
        self.label = label
        self._stop.clear()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def _spin(self) -> None:
        for frame in itertools.cycle(self.FRAMES):
            if self._stop.wait(0.08):
                return
            sys.stdout.write(f"\r{CYAN}{frame}{RESET} {DIM}{self.label}…{RESET}\033[K")
            sys.stdout.flush()

    def stop(self) -> None:
        if not self.enabled or self._thread is None:
            return
        self._stop.set()
        self._thread.join()
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()


class TurnRenderer:
    """Streams classified items to stdout as cards; accumulates the graph diff."""

    def __init__(self, *, width: int, color: bool, spinner: Spinner, stream_text: bool = False):
        self.width, self.color, self.spinner = width, color, spinner
        self.stream_text = stream_text
        self.changes = empty_changes()
        self.pending_args: dict[str, dict] = {}
        self.last_grounding: dict | None = None
        self.displayed_text = ""
        self.text_stream_open = False

    def _emit(self, lines: list[str]) -> None:
        for line in lines:
            print(line, flush=True)

    def _close_text_stream(self) -> None:
        if self.text_stream_open:
            print(flush=True)
            self.text_stream_open = False

    def _write_text_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        if not self.text_stream_open:
            sys.stdout.write("\n⏺ ")
            self.text_stream_open = True
        out = paint(BOLD, chunk, self.color) if self.color else chunk
        sys.stdout.write(out)
        sys.stdout.flush()
        self.displayed_text += chunk

    def _handle_stream_text(self, event: dict) -> bool:
        """Print incremental text; return True if this event was fully handled."""
        if not self.stream_text:
            return False
        chunk = stream_text_chunk(event)
        if chunk is None:
            return False
        self.spinner.stop()
        if event.get("partial"):
            self._write_text_chunk(chunk)
            return True
        if self.displayed_text:
            if chunk != self.displayed_text:
                remainder = (chunk[len(self.displayed_text):]
                             if chunk.startswith(self.displayed_text) else chunk)
                if remainder:
                    self._write_text_chunk(remainder)
            self._close_text_stream()
            return True
        return False

    def handle_event(self, event: dict) -> None:
        if self._handle_stream_text(event):
            return
        items = classify_event(event)
        if self.displayed_text:
            items = [i for i in items if i["kind"] != "text"]
        if not items:
            return
        self._close_text_stream()
        self.spinner.stop()
        next_label = "thinking"
        for item in items:
            kind = item["kind"]
            if kind == "grounding":
                if item["summary"] != self.last_grounding:
                    self.last_grounding = item["summary"]
                    self._emit(render_grounding_card(
                        item["summary"], width=self.width, color=self.color))
            elif kind == "skill_call":
                self.pending_args[item["name"]] = item["args"]
                self._emit(render_skill_banner(
                    item["name"], item["args"], width=self.width, color=self.color))
                next_label = f"running {item['name']}"
            elif kind == "skill_result":
                args = self.pending_args.pop(item["name"], None)
                apply_change(self.changes, item["name"], item["response"], args)
                self._emit([render_result_line(
                    item["name"], item["response"], color=self.color)])
            elif kind == "thought":
                snippet = " ".join(item["text"].split())[:self.width - 4]
                self._emit([paint(DIM, f"  ✻ {snippet}", self.color)])
            elif kind == "text":
                self._emit(render_text_block(
                    item["text"], width=self.width, color=self.color))
            elif kind == "error":
                self._emit([paint(RED, f"  ✗ {item['text']}", self.color)])
        self.spinner.start(next_label)

    def finish(self) -> None:
        self.spinner.stop()
        self._close_text_stream()
        self.displayed_text = ""
        print()
        self._emit(render_changes_card(self.changes, width=self.width, color=self.color))


def _post(url: str, payload: dict, timeout: int = 300) -> bytes:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("message")
    ap.add_argument("--session", required=True)
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--sse", action="store_true",
                    help="stream events as they happen (camera-friendly, animated)")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args()

    color = not args.no_color and (args.sse or sys.stdout.isatty())
    width = min(shutil.get_terminal_size((100, 30)).columns, 100)
    spinner = Spinner(enabled=args.sse and sys.stdout.isatty() and not args.no_color)
    renderer = TurnRenderer(width=width, color=color, spinner=spinner, stream_text=args.sse)

    # idempotent session create (409/400 if it exists — both fine)
    try:
        _post(f"{args.base}/apps/{APP}/users/{USER}/sessions/{args.session}", {})
    except urllib.error.HTTPError:
        pass

    payload = {
        "appName": APP, "userId": USER, "sessionId": args.session,
        "newMessage": {"role": "user", "parts": [{"text": args.message}]},
        "streaming": args.sse,
    }
    try:
        if args.sse:
            req = urllib.request.Request(
                f"{args.base}/run_sse", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            spinner.start("contacting person8")
            with urllib.request.urlopen(req, timeout=300) as resp:
                for event in iter_sse_events(resp):
                    renderer.handle_event(event)
        else:
            events = json.loads(_post(f"{args.base}/run", payload))
            for e in events:
                renderer.handle_event(e)
        renderer.finish()
    except urllib.error.HTTPError as err:
        spinner.stop()
        print(f"ERROR {err.code}: {err.read()[:300]!r}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
