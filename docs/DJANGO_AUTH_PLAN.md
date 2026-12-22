# Django導入・メールアドレス認証 実装計画

## 1. 決定した仕様

- ログインID：メールアドレス
- 認証方法：メールアドレス + パスワード
- アカウント作成：社員本人による自己登録
- 登録項目：氏名、メールアドレス、パスワード、パスワード確認
- メール確認：登録後に確認メールを送り、確認完了までログイン不可
- 権限：通常社員を初期権限とし、管理者だけが管理機能を利用できる
- 画面：既存のNext.jsを継続利用
- 認証・業務API：Djangoへ段階的に集約

メール確認だけでは「その人が自社の社員であること」までは証明できません。社内公開前に会社メールドメインの許可リスト、または管理者承認のどちらかを必ず決めます。会社ドメインがまだ不明なため、現段階では設定値として後から指定できる設計にします。

## 2. 現状の構成と移行上の注意

現在のNext.jsは SQL.js を利用し、プロジェクト直下の nippo.db をメモリに読み込んで更新します。FastAPIも同じ nippo.db を使用しています。

SQL.jsとDjangoが同じSQLiteファイルを同時に更新すると、古いメモリ上のDB内容でファイルを上書きする競合が起きる可能性があります。そのため、認証機能の開発中はDjango専用の backend/django-auth.sqlite3 を使用します。このDBは移行準備用であり、既存の日報データとはまだ統合しません。

最終構成ではDjangoをDBと業務APIの唯一の管理者にします。Next.jsからDBへの直接アクセスをなくし、既存の nippo.db の内容をバックアップしたうえでDjango管理へ移行します。FastAPIは移行完了後に停止・削除します。

## 3. 目標構成

    Browser
      |
      v
    Next.js
      - ログイン画面
      - 新規登録画面
      - 日報・業務計画書画面
      - Django APIへの通信
      |
      v
    Django
      - アカウント登録
      - メールアドレス確認
      - ログイン / ログアウト
      - セッション認証
      - パスワード再設定
      - 社員・管理者の権限確認
      - 日報・業務計画書API
      - Excel出力API
      |
      v
    SQLite（移行後はDjangoだけが読み書きする）

Next.jsとDjangoは、可能なら同一オリジンのリバースプロキシ経由で通信します。ブラウザーからの更新リクエストにはDjangoのCSRFトークンを付けます。セッションCookieはHttpOnly、SameSite=Laxとし、本番環境ではSecureを有効にしてHTTPSで通信します。

## 4. 実装フェーズ

### Phase 0：Djangoの土台（今回）

- Djangoプロジェクトと設定を追加
- メールアドレスを一意のログインIDにするカスタムユーザーモデルを最初から定義
- メール確認前のアカウントは is_active=False
- パスワードバリデーター、セッション、CSRF、環境変数設定を用意
- DjangoのチェックとモデルテストをCIへ追加

### Phase 1：認証API

- GET /api/auth/csrf/：CSRFトークン取得
- POST /api/auth/register/：自己登録、確認メール送信
- POST /api/auth/verify-email/：メール確認
- POST /api/auth/login/：ログイン、セッション発行
- POST /api/auth/logout/：ログアウト、セッション破棄
- GET /api/auth/me/：ログイン中のユーザー取得
- POST /api/auth/password-reset/：パスワード再設定メール送信
- POST /api/auth/password-reset/confirm/：新しいパスワード設定

確認リンクは有効期限付きの署名トークンにします。登録・ログイン・再送信には回数制限を設け、登録済みメールアドレスの有無を外部に漏らさない応答にします。

### Phase 2：Next.js画面との連携

- ログイン画面、新規登録画面、メール確認完了画面を追加
- ログイン状態をヘッダー・画面遷移に反映
- 未ログイン時はログイン画面へ誘導
- ログアウトボタンを追加
- 通信エラー、入力エラー、メール確認待ちを画面に表示

### Phase 3：社員データとの紐付け・権限管理

- Djangoアカウントと既存の社員レコードを一対一で紐付け
- 自己登録ユーザーは通常社員権限で開始
- 管理者のみが社員一覧・管理機能を利用可能
- 一般社員は自分の日報・業務計画書だけを参照・編集可能
- API側でログインユーザーを識別し、リクエストの userId をそのまま信用しない

### Phase 4：業務APIとDBをDjangoへ移行

- 日報、業務計画書、作業分類、保存済み作業のAPIをDjangoへ移植
- Excel出力をDjangoから提供
- 既存SQLiteのバックアップ、スキーマ差分確認、データ移行を実施
- Next.jsのSQL.js直接接続とNext.js API内のDB処理を撤去
- FastAPIの重複APIを停止

### Phase 5：総合テスト・社内公開準備

- 登録、メール確認、ログイン、ログアウト、パスワード再設定
- 未ログインアクセス、他社員データへのアクセス拒否
- 一般社員と管理者の権限差
- CSRF、セッションCookie、入力値検証
- DBバックアップと復元
- HTTPS、SMTP、秘密鍵、許可メールドメインなど本番設定

## 5. セキュリティ上の必須条件

- パスワードはDjango標準のハッシュ化機能で保存し、平文保存しない
- メール確認が終わるまでログインを許可しない
- メール確認トークンには有効期限を設定する
- ログインと登録にはレート制限を設ける
- CSRF保護を無効化しない
- セッションCookieはHttpOnly、SameSite=Lax。本番ではSecureも有効にする
- 権限確認は画面だけでなく、すべてのAPIで実施する
- メール送信設定・SECRET_KEY・許可ドメインは環境変数で管理する
- 本番公開前に会社メールドメイン制限または管理者承認を有効にする

## 6. 今回の実装範囲

この変更ではDjangoのプロジェクト、メールをログインIDとするカスタムユーザーモデル、初回マイグレーション、開発用設定、モデルテストを追加します。登録・ログインAPI、Next.jsの認証画面、既存日報データとの統合は次のフェーズです。

Django専用DBは移行準備用です。現時点ではこの状態を社内本番環境に公開しません。

## 7. 参照

- Django公式ダウンロード：https://www.djangoproject.com/download/
- Django認証カスタマイズ：https://docs.djangoproject.com/en/6.1/topics/auth/customizing/
- Django認証システム：https://docs.djangoproject.com/en/6.1/topics/auth/default/
- Djangoパスワード管理：https://docs.djangoproject.com/en/6.1/topics/auth/passwords/
- Django CSRF保護：https://docs.djangoproject.com/en/6.1/howto/csrf/
