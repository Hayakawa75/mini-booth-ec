# pix-ec（Pixiv風ギャラリー × 在庫連動ミニEC）

Flask と SQLite で構築した、作品投稿・タグ検索・閲覧注意マスク・いいね機能と、セッションカート・トランザクション在庫引き当て・集計ダッシュボードを統合した Web アプリケーションです。

## 主な機能

- **ギャラリー＆発見性**
  - Pixiv を参考にした 3 ペイン風 UI（固定サイドバー、検索バー、横スクロールタグピル、新着/人気順タブ）
  - キーワード検索（タイトル・説明文・タグを対象にエスケープ付き `LIKE` 検索）
  - 多対多タグ絞り込み（`tags` / `work_tags`）
  - 閲覧注意（`is_sensitive`）フラグによるサムネイルぼかし＆表示切替トグル
  - いいね加算（`/works/<id>/like`）
- **作品管理・頒布**
  - 画像アップロード付き作品投稿（`/works/new`）
  - 作品編集・在庫補充・画像差し替え（`/works/<id>/edit`）
  - セッションベースのカート追加・数量更新（在庫上限クランプ）・削除
- **注文処理・集計**
  - `BEGIN IMMEDIATE` トランザクションによる在庫検証・注文確定・在庫減算（`/checkout`）
  - 注文履歴（`/orders`）
  - 集計ダッシュボード（`/stats`：作品数、いいね合計、在庫切れ件数、閲覧注意数、注文数、累計売上、タグ別作品数）

## アーキテクチャとデータ設計

```mermaid
erDiagram
    products ||--o{ work_tags : has
    tags ||--o{ work_tags : tagged_with
    orders ||--o{ order_items : contains
    products ||--o{ order_items : sold_as

    products {
        int id PK
        text name
        int price
        int stock
        text description
        text image_path
        int is_sensitive
        int likes_count
        text created_at
    }
    tags {
        int id PK
        text name UK
    }
    work_tags {
        int product_id PK,FK
        int tag_id PK,FK
    }
    orders {
        int id PK
        text customer_name
        int total_price
        text created_at
    }
    order_items {
        int id PK
        int order_id FK
        int product_id FK
        int quantity
        int unit_price
    }
```

### 設計上の判断

- **在庫整合性（`BEGIN IMMEDIATE`）**: 注文確定時に書き込みロックを早期取得し、在庫再確認・`orders` 作成・`order_items` 記録・`products.stock` 減算を 1 トランザクションで実行。失敗時は `ROLLBACK` して不整合を防ぎます。
- **アップロード保護**: `werkzeug.utils.secure_filename` と拡張子ホワイトリスト（`png`, `jpg`, `jpeg`, `webp`, `gif`）、UUID リネーム、`MAX_CONTENT_LENGTH`（5MB）を組み合わせています。
- **SQL インジェクション対策**: プレースホルダによるパラメータ化に加え、検索クエリは `\` / `%` / `_` をエスケープして `ESCAPE '\'` で評価します。

## セットアップと起動

```powershell
# 仮想環境の作成と有効化
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 依存パッケージの導入
pip install flask pytest

# アプリ起動
.\.venv\Scripts\python.exe app.py
```

ブラウザで `http://127.0.0.1:5000/` にアクセスします。

## テスト実行

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## トラブルシューティング記録

- **症状**: テンプレート側の `url_for('work_new')` で `BuildError` が発生し、`test_client()` では 200 になるのにブラウザだけ失敗。
- **原因**: 仮想環境（`.venv`）ではなく `WindowsApps` 側の Python プロセスが古い `app.py` を掴んだまま残存していたこと。
- **対応**: `Get-CimInstance` で対象 PID を特定して停止し、実行を `.\.venv\Scripts\python.exe` に統一。

## 今後の拡張案

- ユーザー認証・投稿者オーナー認可
- 注文キャンセル時の在庫戻し（返金・ステータス管理）
- ページネーションとインデックス追加
