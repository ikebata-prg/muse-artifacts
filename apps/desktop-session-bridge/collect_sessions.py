# -*- coding: utf-8 -*-
"""
Desktop Session Bridge - collector (Windows / Python stdlib only)

Scans local Claude Code and Codex session files, builds a metadata-only
snapshot (desktop-sessions/sessions.json inside this repo clone), and
pushes it to GitHub. Muse reads the snapshot and mirrors it into the
Claude/Codex console Space.

No transcript bodies are uploaded: only ids, titles (first prompt
excerpt), project paths, timestamps, message counts and an inferred
status. Status inference: last activity <= 10 min ago -> "running",
otherwise "completed" (it is an estimate from file timestamps).
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))
MAX_SESSIONS_PER_AGENT = 50
RUNNING_WINDOW_MIN = 10
TITLE_LEN = 80

REPO_ROOT = Path(__file__).resolve().parents[2]


def host_name():
    raw = os.environ.get("COMPUTERNAME", "desktop")
    safe = "".join(c if (c.isalnum() or c in "-_") else "-" for c in raw).strip("-")
    return safe or "desktop"


HOST = host_name()
# One snapshot file per machine, so several PCs can report without
# overwriting each other: desktop-sessions/sessions-<HOST>.json
OUT_FILE = REPO_ROOT / "desktop-sessions" / f"sessions-{HOST}.json"
LEGACY_FILE = REPO_ROOT / "desktop-sessions" / "sessions.json"
HOME = Path.home()


def iso(dt):
    return dt.astimezone(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


SKIP_PREFIXES = ("<environment_context>", "<system-reminder>", "[escaped: system-reminder>",
                 "Caveat:", "# AGENTS.md instructions", "<INSTRUCTIONS>",
                 "<local-command-caveat>", "<command-name>", "<command-message>",
                 "<command-args>", "<local-command-stdout>", "<bash-input>", "<bash-stdout>")


def clean_title(text):
    text = " ".join(str(text).split())
    # Percent-encoded fragments (e.g. file names in prompts) look like
    # mojibake; decode them when they are valid UTF-8 escapes.
    if "%" in text:
        try:
            from urllib.parse import unquote
            decoded = unquote(text, encoding="utf-8", errors="strict")
            if decoded != text:
                text = " ".join(decoded.split())
        except Exception:
            pass
    # A wrapper block may precede the real prompt; keep the remainder.
    for opener, closer in (("<local-command-caveat>", "</local-command-caveat>"),
                           ("<system-reminder>", "</system-reminder>"),
                           ("<INSTRUCTIONS>", "</INSTRUCTIONS>")):
        if text.startswith(opener) and closer in text:
            rest = text.split(closer, 1)[1].strip()
            if rest:
                text = rest
            break
    # System-injected or command-echo blocks are not titles; returning ""
    # makes the scanner keep looking at later user messages.
    if text.startswith(SKIP_PREFIXES):
        return ""
    return text[:TITLE_LEN]


def first_user_text_from_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") in ("text", "input_text"):
                parts.append(c.get("text", ""))
        return "\n".join(parts)
    return ""


def scan_claude():
    base = HOME / ".claude" / "projects"
    out = []
    if not base.exists():
        return out
    files = sorted(base.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files[:MAX_SESSIONS_PER_AGENT]:
        try:
            st = path.stat()
            session_id = path.stem
            cwd = ""
            title = ""
            summary = ""
            started = None
            count = 0
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    count += 1
                    if count > 400 and title and cwd:
                        # enough metadata; keep counting cheaply below
                        count += sum(1 for _ in fh)
                        break
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    if not cwd and d.get("cwd"):
                        cwd = str(d["cwd"])
                    if d.get("sessionId"):
                        session_id = str(d["sessionId"])
                    if not summary and d.get("type") == "summary" and d.get("summary"):
                        summary = clean_title(d["summary"])
                    ts = parse_ts(d.get("timestamp"))
                    if ts and started is None:
                        started = ts
                    if not title and d.get("type") == "user":
                        msg = d.get("message") or {}
                        t = clean_title(first_user_text_from_content(msg.get("content")))
                        if t:
                            title = t
            last = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            out.append({
                "id": "claude:" + session_id,
                "agent": "claude",
                "title": title or summary or (Path(cwd).name if cwd else path.parent.name),
                "project": Path(cwd).name if cwd else path.parent.name,
                "workdir": cwd,
                "started_at": iso(started) if started else iso(last),
                "last_activity_at": iso(last),
                "message_count": count,
            })
        except Exception as e:
            print(f"skip {path}: {e}", file=sys.stderr)
    return out


def scan_codex():
    base = HOME / ".codex" / "sessions"
    out = []
    if not base.exists():
        return out
    files = sorted(base.rglob("rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files[:MAX_SESSIONS_PER_AGENT]:
        try:
            st = path.stat()
            session_id = path.stem
            cwd = ""
            title = ""
            started = None
            count = 0
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    count += 1
                    if count > 400 and title and cwd:
                        count += sum(1 for _ in fh)
                        break
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    ts = parse_ts(d.get("timestamp"))
                    if ts and started is None:
                        started = ts
                    p = d.get("payload") or {}
                    if d.get("type") == "session_meta":
                        if p.get("id"):
                            session_id = str(p["id"])
                        if p.get("cwd"):
                            cwd = str(p["cwd"])
                    if not title and d.get("type") == "response_item" and p.get("type") == "message" and p.get("role") == "user":
                        t = clean_title(first_user_text_from_content(p.get("content")))
                        if t:
                            title = t
            last = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            out.append({
                "id": "codex:" + session_id,
                "agent": "codex",
                "title": title or (Path(cwd).name if cwd else "codex session"),
                "project": Path(cwd).name if cwd else "",
                "workdir": cwd,
                "started_at": iso(started) if started else iso(last),
                "last_activity_at": iso(last),
                "message_count": count,
            })
        except Exception as e:
            print(f"skip {path}: {e}", file=sys.stderr)
    return out


def main():
    now = datetime.now(tz=timezone.utc)
    sessions = scan_claude() + scan_codex()
    for s in sessions:
        last = parse_ts(s["last_activity_at"])
        s["status"] = "running" if last and (now - last) <= timedelta(minutes=RUNNING_WINDOW_MIN) else "completed"
    sessions.sort(key=lambda s: s["last_activity_at"], reverse=True)
    snapshot = {
        "host": HOST,
        "generated_at": iso(now),
        "sessions": sessions,
    }
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT_FILE} ({len(sessions)} sessions)")

    no_window = {"creationflags": 0x08000000} if os.name == "nt" else {}

    def git(*args):
        return subprocess.run(["git", "-C", str(REPO_ROOT)] + list(args),
                              capture_output=True, text=True, timeout=120, **no_window)
    git("add", f"desktop-sessions/sessions-{HOST}.json")
    # Retire the legacy single-file snapshot once this host has its own
    # file, so stale data from the shared file stops shadowing it.
    if LEGACY_FILE.exists():
        try:
            legacy_host = json.loads(LEGACY_FILE.read_text(encoding="utf-8")).get("host")
        except Exception:
            legacy_host = None
        if legacy_host == HOST:
            LEGACY_FILE.unlink()
            git("add", "desktop-sessions/sessions.json")
    if git("diff", "--cached", "--quiet").returncode == 0:
        print("no changes")
        return
    git("commit", "-m", "Update desktop sessions snapshot")
    git("pull", "--rebase", "--autostash", "--quiet")
    r = git("push", "origin", "HEAD")
    if r.returncode != 0:
        print("push failed:", r.stderr[-500:], file=sys.stderr)
        sys.exit(1)
    print("pushed")


if __name__ == "__main__":
    main()
