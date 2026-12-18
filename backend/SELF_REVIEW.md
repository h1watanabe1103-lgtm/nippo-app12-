# セルフレビュー表（Python API）

対象：日報API・業務計画書API

| 確認項目 | 確認内容 | 対応状況 | 備考 |
|---|---|---|---|
| 日報保存・取得 | POST /reports、GET /reports | 既存実装 | 既存の仕様を維持 |
| 業務計画書保存 | POST /plans | 実装 | KPIとslotsを保存。同じ社員・提出日があれば計画書だけ更新 |
| 業務計画書取得 | GET /plans?date=...&userId=... | 実装 | 旧APIと同じレスポンス項目 |
| 前日分取得 | GET /plans?date=...&userId=...&source=previous | 実装 | カレンダー上の前日を取得。取得のみでDB保存はしない |
| 時間帯 | slotsのキー1・2・3 | 実装 | 午前、午後前半、午後後半 |
| 行数 | 各時間帯最大6行 | 実装 | 完全な空行はDBに保存しない |
| 作業分類 | 旧画面の7分類 | 実装 | 開発、設計、調査、会議、レビュー、問い合わせ対応、その他 |
| 入力チェック | KPI・作業名・所要時間・期限・備考 | テストコード追加 | 旧Next.js版の上限・必須条件を反映 |
| 日報データの保持 | 既存daily_reportsレコードを更新 | テストコード追加 | 日報の所感・作業行を削除しない |
| Excel雛形 | openpyxlでbackend/templates/print-template.xlsxを読み込む | 実装 | 既存の2シート構成を維持 |
| 固定セルへの出力 | G3、G4、B5、予定行B/C/D/F/G、D28 | テストコード追加 | テンプレートのセル書式は変更しない |
| 予工数・完了有無 | E列・H列 | テストコード追加 | 空欄のまま出力 |
| Excel出力API | POST /plans/export | 実装 | xlsxファイルをレスポンスとして返す |
| SQL | 値を ? プレースホルダで渡す | 実装 | SQL文字列への値の連結なし |

## ローカルでのテスト

backendフォルダで次を実行します。

```powershell
py -m unittest discover -s tests -v
```

業務計画書APIのテストは `tests/test_plan_api.py`、Excel出力と固定セル・空欄・書式保持のテストは `tests/test_plan_export.py` に追加しています。コードを取得したPCで上記コマンドを実行し、全テストが成功することを確認してください。
