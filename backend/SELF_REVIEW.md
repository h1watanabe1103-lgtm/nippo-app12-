# セルフレビュー表（Python API）

対象：日報API・業務計画書API

| 確認項目 | 確認内容 | 対応状況 | 備考 |
|---|---|---|---|
| 日報保存 | POST /reports | 既存実装 | 同じ社員・日付は更新 |
| 日報取得 | GET /reports/{report_id}、GET /reports | 既存実装 | ID・日付・社員IDで取得 |
| 業務計画書保存 | POST /plans | 実装 | KPIと予定行を保存。同じ社員・日付は更新 |
| 業務計画書取得 | GET /plans/{plan_id}、GET /plans | 実装 | IDまたは日付・社員IDで取得 |
| 業務計画書一覧 | GET /plans | 実装 | 日付・社員IDで絞り込み |
| 前日分の複製 | POST /plans/copy-previous | 実装 | 前日のKPIと予定行を複製し、対象日だけ変更 |
| 日報との共存 | 同じ社員・日付のdaily_reportsレコードを共有 | 実装 | 計画書の更新で日報内容を削除しない |
| 入力チェック | 社員ID、日付、KPI、時間帯、予定行 | テストコード追加 | 不正な時間帯はHTTP 422 |
| 未登録の社員 | 存在しない社員IDで保存 | テストコード追加 | HTTP 404 |
| 前日分が存在しない場合 | 複製元の計画書がない | テストコード追加 | HTTP 404 |
| SQL | 値を ? プレースホルダで渡す | 実装 | SQL文字列への値の連結なし |

## ローカルでのテスト

backendフォルダで次を実行します。

```powershell
py -m unittest discover -s tests -v
```

業務計画書APIのテストは `tests/test_plan_api.py` に追加しています。コードを取得したPCで上記コマンドを実行し、全テストが成功することを確認してください。
