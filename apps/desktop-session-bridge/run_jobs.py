# -*- coding: utf-8 -*-
"""
Desktop Session Bridge - job runner (Windows / Python stdlib only)

Polls desktop-sessions/jobs.json in this repo clone. Jobs that Muse
wrote with status "approved" (only after the user's approval) are
executed locally: Claude Code or Codex is started non-interactively in
the job's workdir, and the status + result are written back to
jobs.json and pushed. Full output goes to
desktop-sessions/results/<job_id>.log (truncated).

Safety:
- Only agent in {"claude", "codex"}; prompt is passed as ONE argument
  with shell=False (never through a shell).
- workdir must exist and be under one of allowed_roots (config).
- One job at a time; per-job timeout; jobs with other statuses are
  never executed.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))
REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS_FILE = REPO_ROOT / "desktop-sessions" / "jobs.json"
RESULTS_DIR = REPO_ROOT / "desktop-sessions" / "results"
CONFIG_FILE = Path(__file__).resolve().parent / "runner_config.json"
LOCK_FILE = REPO_ROOT / "desktop-sessions" / ".runner.lock"
LOG_TAIL_CHARS = 1500
LOG_MAX_BYTES = 200_000

DEFAULT_CONFIG = {
    "claude_cmd": ["claude", "-p"],
    "codex_cmd": ["codex", "exec", "--skip-git-repo-check"],
    "allowed_roots": [str(Path.home())],
    "timeout_min": 30,
}


def now_iso():
    return datetime.now(JST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def host_name():
    raw = os.environ.get("COMPUTERNAME", "desktop")
    safe = "".join(c if (c.isalnum() or c in "-_") else "-" for c in raw).strip("-")
    return safe or "desktop"


HOST = host_name()


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception as e:
            print(f"config load failed, using defaults: {e}", file=sys.stderr)
    return cfg


NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


def git(*args, check=False):
    r = subprocess.run(["git", "-C", str(REPO_ROOT)] + list(args),
                       capture_output=True, text=True, timeout=180, **NO_WINDOW)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr[-300:]}")
    return r


def push_changes(message):
    git("add", "desktop-sessions")
    if git("diff", "--cached", "--quiet").returncode == 0:
        return True
    git("commit", "-m", message)
    git("pull", "--rebase", "--autostash", "--quiet")
    r = git("push", "origin", "HEAD")
    if r.returncode != 0:
        print("push failed:", r.stderr[-300:], file=sys.stderr)
        return False
    return True


def save_jobs(data):
    JOBS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def validate(job, cfg):
    if job.get("agent") not in ("claude", "codex"):
        return "agent must be claude or codex"
    prompt = job.get("prompt") or ""
    if not prompt or len(prompt) > 8000:
        return "prompt missing or too long"
    resume = job.get("resume_session_id") or ""
    if resume and not all(c.isalnum() or c in "-_" for c in resume):
        return "resume_session_id has invalid characters"
    wd = Path(job.get("workdir") or "")
    if not wd.is_dir():
        return f"workdir does not exist: {wd}"
    roots = [Path(r).resolve() for r in cfg["allowed_roots"]]
    wdr = wd.resolve()
    if not any(wdr == r or r in wdr.parents for r in roots):
        return f"workdir outside allowed roots: {wd}"
    return None


def build_cmd(job, cfg):
    """Build the agent command. With resume_session_id the job continues
    the existing session on this machine, keeping its context."""
    resume = job.get("resume_session_id") or ""
    if job["agent"] == "claude":
        cmd = list(cfg["claude_cmd"]) + ["--output-format", "json"]
        if resume:
            cmd += ["--resume", resume]
        cmd.append(job["prompt"])
        return cmd
    # codex
    if resume:
        return ["codex", "exec", "resume", resume, "--skip-git-repo-check", "--json", job["prompt"]]
    return list(cfg["codex_cmd"]) + ["--json", job["prompt"]]


def extract_answer(job, stdout_text):
    """Return (answer_text, session_id). Claude's --output-format json
    wraps the answer in an envelope with session_id; Codex --json emits
    JSONL whose first event carries thread_id and whose agent_message
    items carry the answer. Falls back to raw stdout."""
    if job["agent"] == "claude":
        try:
            env = json.loads(stdout_text)
            if isinstance(env, dict) and "result" in env:
                return str(env.get("result") or ""), str(env.get("session_id") or "")
        except Exception:
            pass
        return stdout_text, ""
    answer = ""
    session_id = ""
    for line in stdout_text.splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "thread.started" and ev.get("thread_id"):
            session_id = str(ev["thread_id"])
        item = ev.get("item") or {}
        if ev.get("type") == "item.completed" and item.get("type") == "agent_message":
            answer = str(item.get("text") or answer)
    return (answer or stdout_text), session_id


def run_job(job, cfg):
    cmd = build_cmd(job, cfg)
    started = time.time()
    stdout_text = ""
    try:
        p = subprocess.run(cmd, cwd=job["workdir"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL,
                           timeout=cfg["timeout_min"] * 60, shell=False, **NO_WINDOW)
        stdout_text = p.stdout or ""
        out = stdout_text + ("\n[stderr]\n" + p.stderr if p.stderr else "")
        code = p.returncode
        status = "completed" if code == 0 else "failed"
    except subprocess.TimeoutExpired as e:
        stdout_text = ((e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))
        out = stdout_text
        code = None
        status = "failed"
        out += f"\n[runner] timeout after {cfg['timeout_min']} min"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = RESULTS_DIR / f"{job['id']}.log"
    log_path.write_text(out[-LOG_MAX_BYTES:], encoding="utf-8", errors="replace")
    job["status"] = status
    job["exit_code"] = code
    job["finished_at"] = now_iso()
    job["duration_sec"] = round(time.time() - started, 1)
    # The summary is the agent's answer: extract it from stdout (stderr
    # is mostly startup warnings and would bury the answer in the tail),
    # and record the session id so the session can be continued later,
    # from another job or interactively on this PC (--resume).
    answer, session_id = extract_answer(job, stdout_text)
    summary_src = answer.strip() or out.strip()
    job["result_summary"] = summary_src[-LOG_TAIL_CHARS:]
    if session_id:
        job["session_id"] = session_id
    elif job.get("resume_session_id"):
        job["session_id"] = job["resume_session_id"]
    job["result_log"] = f"desktop-sessions/results/{job['id']}.log"


def main():
    if LOCK_FILE.exists():
        try:
            age = time.time() - LOCK_FILE.stat().st_mtime
            if age < 35 * 60:
                print("another run in progress; skip")
                return
        except Exception:
            pass
    git("pull", "--rebase", "--autostash", "--quiet")
    if not JOBS_FILE.exists():
        print("no jobs.json yet")
        return
    data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    cfg = load_config()
    pending = [j for j in data.get("jobs", [])
               if j.get("status") == "approved"
               and (not j.get("target_host") or j.get("target_host") == HOST)]
    if not pending:
        print("no approved jobs for this host")
        return
    LOCK_FILE.write_text(now_iso(), encoding="utf-8")
    try:
        for job in pending:
            err = validate(job, cfg)
            if err:
                job["status"] = "failed"
                job["error"] = err
                job["finished_at"] = now_iso()
                save_jobs(data)
                push_changes(f"Job {job['id']} rejected: {err[:60]}")
                continue
            job["status"] = "running"
            job["started_at"] = now_iso()
            job["claimed_by"] = HOST
            save_jobs(data)
            if not push_changes(f"Job {job['id']} started"):
                # Could not publish the claim (e.g. another machine won
                # the race). Reload and execute only if the claim on
                # record is still this machine's.
                git("pull", "--rebase", "--autostash", "--quiet")
                try:
                    fresh = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
                    mine = next((j for j in fresh.get("jobs", []) if j.get("id") == job["id"]), None)
                except Exception:
                    mine = None
                if not mine or mine.get("claimed_by") != HOST or mine.get("started_at") != job["started_at"]:
                    print(f"job {job['id']}: claim lost, skip")
                    continue
                data = fresh
                job = mine
            run_job(job, cfg)
            save_jobs(data)
            push_changes(f"Job {job['id']} {job['status']}")
            print(f"job {job['id']}: {job['status']}")
    finally:
        LOCK_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
