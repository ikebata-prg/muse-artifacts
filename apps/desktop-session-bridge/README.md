# Desktop Session Bridge

デスクトップPC（常時起動）で動いている Claude Code / Codex のセッションを、
Muse の「Claude・Codexコンソール」スペースから見えるようにするための橋渡し。

## 仕組み

```
[デスクトップPC] collect_sessions.py（5分おき）
    ~/.claude/projects と ~/.codex/sessions を走査し、メタ情報だけを抽出
        ↓ git push
[GitHub] muse-artifacts / desktop-sessions/sessions.json
        ↓ Muse が定期取得
[コンソール] 「デスクトップPC」出所のセッションとして表示
```

- Muse から PC へは直接届かないため、記事（Zenn: muse-orchestration）の
  bridge の役割を GitHub で代用している。
- アップロードするのはメタ情報のみ（セッションID、最初のプロンプトの抜粋、
  プロジェクトパス、日時、メッセージ数、推定ステータス）。会話の中身は送らない。
- ステータスはファイル更新時刻からの推定（10分以内に更新があれば「実行中」）。
  ライブ表示ではなく、数分遅れのスナップショット。

## セットアップ（PCで1回だけ）

```powershell
git clone https://github.com/ikebata-prg/muse-artifacts.git $env:USERPROFILE\muse-artifacts
powershell -ExecutionPolicy Bypass -File $env:USERPROFILE\muse-artifacts\apps\desktop-session-bridge\setup.ps1
```

前提：git（GitHub へ push できる状態）と Python 3。

## 止め方

```powershell
Unregister-ScheduledTask -TaskName MuseDesktopSessionBridge -Confirm:$false
Unregister-ScheduledTask -TaskName MuseDesktopJobRunner -Confirm:$false
```

## ジョブ実行（Muse 始点で PC にセッションを作る）

`run_jobs.py` が1分おきに `desktop-sessions/jobs.json` を確認し、
Muse が `status: "approved"` で書いたジョブだけを実行する。

- 承認の流れ：ユーザーがチャット／コンソールで承認 → Muse が jobs.json に
  approved で登録 → PC が次回ポーリングで起動。承認前のジョブ（pending）は
  絶対に実行しない。
- 実行は非対話（`claude -p` / `codex exec`）。プロンプトはシェルを通さず
  単一引数で渡す。作業フォルダは `runner_config.json` の `allowed_roots`
  （既定はホームフォルダ配下）の内側だけ許可。
- 同時実行は1件まで。1件の上限は30分（config で変更可）。
- 結果は jobs.json に status / exit_code / result_summary を書き戻し、
  全文ログは `desktop-sessions/results/<job_id>.log` に置く。
- 起動したセッション自体も、コレクタ経由でコンソールに現れる。

対話セッションが作業中の権限プロンプトで止まった場合の遠隔承認は、
この仕組みでは扱わない（PC 側にハーネスが要る別段階の課題）。

## 検証の分担（運用ルール）

この橋渡しを使うジョブ運用では、記事と同じく検証を分ける。

- 作る側と確かめる側は別のハーネスにする（例：Claude Code が実装 → Codex が検証）。
- レビュー依頼には対象の成果物だけを示し、疑わしい点の一覧は渡さない。
- 完了の条件は3つ：ジョブが終了したこと、検証側が確認済みであること、
  最後に Muse 自身が成果物を確かめること。1つでも欠ければ未完了として扱う。
