#!/usr/bin/env python3
"""Open the latest job session interactively on this PC.

Reads desktop-sessions/jobs.json from the local muse-artifacts clone,
finds finished jobs that recorded a session_id for this host, and
resumes the chosen one in a real console:

    claude --resume <session_id>     /     codex resume <session_id>

No Muse app and no manual session-id copying needed: the id travels
inside jobs.json, which is already synced to this PC by git.

Run:  py resume_latest.py
"""

import json
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
JOBS_FILE = REPO_ROOT / "desktop-sessions" / "jobs.json"


def main():
    host = socket.gethostname()
    if not JOBS_FILE.exists():
        print(f"jobs.json が見つかりません: {JOBS_FILE}")
        return 1
    try:
        data = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"jobs.json を読めません: {e}")
        return 1

    jobs = []
    seen = set()
    for j in data.get("jobs", []):
        sid = j.get("session_id")
        if not sid or sid in seen:
            continue
        if j.get("status") not in ("completed", "failed"):
            continue
        if j.get("claimed_by") not in (None, host) and j.get("target_host") not in (None, host):
            continue
        seen.add(sid)
        jobs.append(j)
    jobs.sort(key=lambda j: j.get("finished_at") or "", reverse=True)

    if not jobs:
        print("続けられるジョブのセッションがまだありません。")
        print("（ジョブが完了すると、ここにセッションが溜まっていきます）")
        return 0

    if len(jobs) == 1:
        job = jobs[0]
    else:
        print("続けられるセッション:")
        for i, j in enumerate(jobs[:9], 1):
            print(f"  {i}. [{j.get('agent')}] {j.get('title') or '(無題)'}"
                  f"  （終了: {j.get('finished_at') or '?'}）")
        try:
            ans = input("番号を入力（Enterで1番）: ").strip()
        except EOFError:
            ans = ""
        idx = int(ans) - 1 if ans.isdigit() else 0
        if not (0 <= idx < len(jobs)):
            idx = 0
        job = jobs[idx]

    sid = job["session_id"]
    agent = job.get("agent")
    workdir = job.get("workdir") or str(Path.home())
    if not Path(workdir).is_dir():
        print(f"作業フォルダが無いためホームで開きます: {workdir}")
        workdir = str(Path.home())

    cmd = ["claude", "--resume", sid] if agent == "claude" else ["codex", "resume", sid]
    print(f"セッションを開きます: {job.get('title') or '(無題)'}")
    print(f"  agent={agent}  session={sid}")
    print(f"  workdir={workdir}")
    try:
        return subprocess.run(cmd, cwd=workdir).returncode
    except FileNotFoundError:
        print(f"コマンドが見つかりません: {cmd[0]}（PATH を確認してください）")
        return 1


if __name__ == "__main__":
    sys.exit(main())
