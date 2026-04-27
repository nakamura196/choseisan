# 調整さん自動回答プロジェクト

このリポジトリは、調整さん（chouseisan.com）の出欠回答を Playwright で自動化し、
Google カレンダーと照合した出欠判定を Claude が担当するワークフロー。

## ワークフロー

```
fetch <url>  → events/<slug>.json テンプレ生成
   ↓
Claude が GoogleカレンダーMCPで予定取得 → ◯△× を埋める
   ↓
submit <slug> → Playwright で送信
```

## カレンダー → 出欠 判定ルール

### スキップする予定

`summary` が以下のプレフィックスで始まる予定は**ブロッキング扱いせずスキップ**する：

- `参考：` … 情報共有用の参考情報。実際は時間を拘束しない
  - 例: `参考：Semantic Annotation for the Ancient World Conference 2026`
  - 例: `参考：PCの一覧表の作成`

### ブロッキング扱いする予定

以下は通常通り、その時間帯と重なる候補を `×` とする：

- 時間指定イベント（`dateTime` を持つ）
- 終日イベント（`date` を持つ）で `transparency` が `transparent` でないもの
- `summary` が `終日：` で始まる予定（明示ラベルだが予定自体は実在）
  - 例: `終日：NDL1`, `終日：NDL2` も透過設定なら空き扱い、それ以外なら通常通りブロック

### 空き扱いする予定

- `transparency: transparent` のイベント（Google Calendar の「予定あり/予定なし」が「予定なし」）

### 答えのマッピング

| 状況 | answer |
|------|--------|
| 候補時間に重なる予定なし | `◯` |
| 直前/直後にバッファゼロで他予定（オンライン前提でも切り上げ困難） | `△` |
| 候補時間と重なる予定あり | `×` |
| 終日ブロッキング予定がある日 | `×` |

### 判定後に必ずユーザー確認

判定結果を提示し、特に以下のケースはユーザーに明示する：

- 終日設定の予定（実際は午前/午後だけNGの可能性）
- transparent な出張・カンファレンス（物理移動でオンラインMTG困難の可能性）
- 直前/直後バッファゼロ（`△` にした場合）

ユーザーから OK が出るまで `submit` は実行しない。

## ファイル構成

| パス | 役割 |
|------|------|
| `cli.py` | サブコマンド: `fetch` / `list` / `submit` |
| `events/<slug>.json` | イベント単位の設定＋出欠 |
| `.env` | `CHOUSEISAN_NAME`（デフォルト氏名） |
| `requirements.txt` | playwright, python-dotenv |

## イベントJSONスキーマ

```json
{
  "slug": "短い識別子",
  "label": "イベント名",
  "url": "調整さんのURL",
  "name": "回答に表示する名前",
  "comment": "コメント欄に入れる文字列（空可）",
  "choices": [
    { "date": "5/7(木) 10:00〜11:00", "answer": "◯" }
  ]
}
```

`answer` は `◯` / `△` / `×` のいずれか（`○` も自動正規化）。

## 調整さんページの DOM（参考）

- 入力フォーム起動: `input#add_btn`（value=「出欠を入力する」）
- 名前: `input#f_name`（`name="name"`）
- 各候補: `input#kouho{N}`（hidden, 1=◯/2=△/3=×）と隣接する `input.oax-{0|1|2}` 画像ボタン
  - `oax-0` = まる, `oax-1` = さんかく, `oax-2` = ばつ
- コメント: `input.hitokoto-input`（`name="hitokoto"`）
- 送信: `input#memUpdBtn`
