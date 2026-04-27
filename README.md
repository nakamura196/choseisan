# 調整さん自動回答

[調整さん](https://chouseisan.com) の出欠回答を [Playwright](https://playwright.dev/python/) で自動入力する CLI です。候補日の `◯` / `△` / `×` 判定は、利用者の Google カレンダーと照合した上で、Claude Code（[claude.ai Google Calendar MCP](https://docs.claude.com/) 経由）に任せる構成です。

## ワークフロー

```
fetch <url>         events/<slug>.json テンプレ生成
   ↓
(Claude に依頼)     Google カレンダー連携で answer を埋めてもらう
   ↓
submit <slug>       Playwright で送信（新規/更新を自動判定）
```

3 段階を独立に再実行できるのが利点です。候補が変わったら fetch だけ、判定だけ試したいなら fill だけ、確認後に submit。

## セットアップ

```bash
git clone https://github.com/<you>/choseisan.git
cd choseisan
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
# .env を開いて CHOUSEISAN_NAME を編集
```

## 使い方

### 1. 候補日の取得

```bash
python cli.py fetch https://chouseisan.com/s?h=<ハッシュ>
```

`events/<slug>.json` が生成されます。`<slug>` はハッシュ先頭12文字、または `--slug my-event` で任意指定可能。

```json
{
  "slug": "abc123def456",
  "label": "○○年度初回ミーティング",
  "url": "https://chouseisan.com/s?h=...",
  "name": "あなたの名前",
  "comment": "",
  "choices": [
    { "date": "5/7(木) 10:00〜11:00", "answer": "×" },
    ...
  ]
}
```

`answer` は初期値が全て `×`。これを `◯` / `△` / `×` に編集します。

### 2. AI で自動判定（Claude Code）

Claude Code を `cd choseisan` で起動して、

> `<slug>` のスケジュールを Google カレンダーと照合して埋めて

と依頼します。`CLAUDE.md` に記述された判定ルール（透過設定の扱い、`参考：` プレフィックスのスキップ等）に従って `events/<slug>.json` の `answer` 欄を更新してくれます。

事前に Claude Code 側で `/mcp` から **claude.ai Google Calendar** を認証しておく必要があります。

手動で編集する場合は単に JSON を書き換えるだけで OK です。

### 3. 送信

```bash
python cli.py submit <slug> --dry-run    # 入力までして送信せず終了
python cli.py submit <slug>              # 本番送信
python cli.py submit <slug> --debug      # ブラウザ表示＋途中で停止（DOM確認用）
```

未登録なら新規登録モード、既に同名で登録済みなら**自動的に更新モード**で動作します。

### イベント一覧

```bash
python cli.py list
#   abc123def456  ○○年度初回ミーティング  43件 ◯18 △2 ×23  [中村太郎]
```

## 判定ルールの管理

カレンダーから `◯` / `△` / `×` を導く判定ルールは [`CLAUDE.md`](./CLAUDE.md) に記述しています。`参考：` プレフィックスのイベントをスキップ、`transparency: transparent` を空き扱い、終日設定は通常通りブロック ── など。利用者ごとの命名習慣に合わせて自由に書き換えてください。

## アーキテクチャ

| パス | 役割 |
|---|---|
| `cli.py` | サブコマンド `fetch` / `list` / `submit` |
| `CLAUDE.md` | Claude Code 向けの作業手順とカレンダー判定ルール |
| `events/<slug>.json` | イベント単位の設定＋出欠（gitignore） |
| `.env` | `CHOUSEISAN_NAME`（fetch時のデフォルト氏名、gitignore） |

調整さんは公開 API を持たないため、Playwright で公開ページの DOM を直接操作しています。判明している主な要素は以下です。

| 要素 | セレクタ |
|---|---|
| 入力フォーム起動 | `input#add_btn`（value=`出欠を入力する`） |
| 名前 | `input#f_name`（`name="name"`） |
| 出欠（hidden値）| `input#kouho{N}` 値 1=◯ / 2=△ / 3=× |
| 出欠（クリック対象）| 隣接する `input.oax-{0,1,2}` 画像ボタン |
| コメント | `input.hitokoto-input`（`name="hitokoto"`） |
| 送信 | `input#memUpdBtn` |
| 既存エントリ編集 | 参加者名のリンク（`<a>` テキスト一致でクリック） |

## 留保

- 調整さんの DOM 構造は予告なく変わる可能性があります。本実装は2026年4月時点での観測に基づきます。
- 大量送信や高頻度のクロールには使わないでください。本ツールは「自分の1票を入力する手間を省く」用途を想定しています。
- 本ツールは個人開発の有志プロジェクトで、ミクステンド株式会社（調整さん運営元）とは無関係です。

## ライセンス

[MIT](./LICENSE)
