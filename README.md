# Navi Radar v0.3.5-rc1 | Google 経路判定（配備前）

`radar_assess_route` の署名は既存のまま。大阪・兵庫の概略地点向け。通常の
`radar_weather`、`radar_local_overview` は従来の Open-Meteo。気象庁も独立。
Google の経路判定は他社の値を混ぜない。Colab のデモキーや試験コードは不要。

### 設定と確認

- `RADAR_ROUTE_PROVIDER` 未設定または `open-meteo` なら従来動作。
  `google` を指定して `GOOGLE_WEATHER_API_KEY` に Weather API 専用の標準キーをシークレットとして設定する。
  不明なプロバイダーや Google 選択中のキー不足は HOLD。Google が失敗しても他社へ自動転送しない。
- キー種別の自動判別はできない。デモキー使用禁止。標準キーの発行・課金設定・利用条件と
  Google 側の割り当ては事前確認。キーはコード、MCP 引数、ログ、チャットに入れない。
- `radar_status.route_config` は選択中のプロバイダーとキー設定有無のみを確認し、認証試験はしない。
  テストは python -m unittest discover -v。配備後の確認は公開地点の短い時間窓で source と対象時刻を照合。
  切り戻しはプロバイダーを open-meteo に戻す。
- Google への送信は小数2桁座標、時間数、単位、ページ指定と認証用ヘッダー。地点名、勤務情報は送らない。
  出力には Google Maps と 気象データ提供：[株式会社ウェザーニューズ](https://jp.weathernews.com/) の表示を維持。
  https://developers.google.com/maps/documentation/weather/policies
- 1時間値は開始時刻を含み終了時刻を含まない。開始＝終了は該当する1時間。
  現在時をまたいで過去の予報が必要な場合は HOLD。同一座標をまとめ、24時間ごとにページを取得。
  予報の保存・再試行なし。日本向け雷雨確率の省略は0%と解釈しない。
  降水確率40%超・降水量正・雨雪雷の天気は AVOID。1～40%や不明は HOLD。
  既に確認された危険は他地点の取得失敗より優先。雨雲・路面・警報・走行可否は未判定。
- 事前にページ数を予約し、失敗分も含め直近24時間30回、既存の経路枠も共用。
  SQLite は時刻と予約件数だけを保持する。保存先は `RADAR_GOOGLE_BUDGET_DB`（既定 radar-google-budget.sqlite3）。
  DB 障害時は HOLD。複数インスタンスや一時ディスク交換によるリセット、他アプリからの使用は防げず、無料保証はない。

---

# Navi Radar v0.3.1 | 統合観測プラグイン

1 GitHub repository / 1 Render service / 1 MCP endpoint (`/mcp`)。Navi Councilとは独立。個人・非商用の読み取り用途に限定。有料APIへのフォールバックなし。**全MCP通信にOAuth必須。v0.2.2-auth-testで接続済みの認証設定を維持。v0.3.0の実環境検証は別途必要。**

## 搭載機能（MCP tool 12個）

| tool | 実装内容 | 注意 |
|---|---|---|
| radar_status | バージョン、直近のHTTP取得結果、ローカル制限 | 新規通信なし、HTTP成功と内容の有効性は別 |
| radar_assess_route | 最大8地点、48時間以内、時間窓6時間以内、降雨予報判定 | 雨雲・路面・警報未確認、走行許可ではない |
| radar_weather | 1–48時間、気温・湿度・降水量・確率・風・天気コード | モデル予報 |
| radar_air_quality | PM2.5、PM10、NO₂、O₃の時間別モデル予報 | 実測ではない |
| radar_geocode | 市区町村名の検索 | 候補から地点を確認、個人住所禁止 |
| radar_rain_images | RainViewerの直近3フレームとカバレッジ画像へのURL | 画像の画素取得・自動判読なし、将来予報なし |
| radar_official_feed | 気象庁・日銀・財務省・国交省の7フィード | 見出し・配信時刻・リンク、現在の警報状態や本文の地域適用は未解析 |
| radar_earthquakes | USGS世界地震 M2.5以上・過去24時間 | 震度・津波警報の代替ではない |
| radar_exchange_rate | Frankfurter日次為替参考値 | リアルタイムの売買レートではない |
| radar_official_links | 道路、鉄道、在庫、雨雲、災害、経済、ニュースの公式確認先 | LINK_ONLY。取得したデータではない |
| radar_feed_bundle | 最大3つの公式フィードを同時指定（順次取得）、各1〜10件 | 部分失敗はPARTIALとして明示 |
| radar_local_overview | 気象・大気質・雨雲画像リンクをまとめて取得、1〜12時間 | 雨雲画像の解析・安全判定はしない |

### 未搭載（明示的な制約）
- 道路の渋滞・規制・鉄道の遅延の直接取得。JARTICのAPIは利用規約への同意が必要なものがあり、ODPTは利用者登録・キー取得とデータセット別の条件確認が必要。
- 店舗在庫の直接取得、一般ニュースの網羅的検索、株価、日銀統計の数値API（RSS見出しは対応）。
- 雨雲の画像解析、接近判定、気象警報の現在の有効・解除状態、津波警報の対象地域、緊急地震速報の即時通知。防災・安全判断は気象庁等の最新公式情報で確認する。長期XMLフィードは毎時更新。
- 自動巡回・プッシュ通知・Navi Memoryへの自動保存・既存タスクとの連携。
- v0.3.0のMCP実環境接続、外部データとの結合試験。

## 更新手順（認証済み v0.2.2-auth-test から）

1. 更新用ZIPの7ファイルを解凍し、既存の `navi-radar` リポジトリのルートにアップロードしてCommit changes。`server.py` と `README.md` は上書き、`radar.py`, `observations.py`, `test_radar.py`, `test_observations.py`, `test_bundles.py` は追加。認証関連4ファイル（`radar_auth.py`, `requirements.txt`, `render.yaml`, `test_radar_auth.py`）は変更しない。
2. Renderで既存サービスの最新コミットをデプロイ。自動デプロイされない場合は Manual Deploy → Deploy latest commit。既存の環境変数・URL・Free設定・Build/Start Commandを維持する。新しいサービスやAPIキーは不要。
3. デプロイログで単体試験77件とサービス起動を確認する。`/health` が200、未認証 `/mcp` が401、ChatGPTの既存接続で `radar_status` が `status: ok` / `version: 0.3.0` を返すことを確認する。古いツール一覧だけ表示される場合は既存プラグインのツール更新を確認する。削除・再登録やAuth0の変更を最初の対応にしない。
4. 公開都市を使った実API試験で個別の観測機能を確認する。接続障害ならRenderのログを確認し、必要に応じて直前の動作確認済みコミットへ戻す。認証試験版の成功は観測APIの成功を意味しない。
5. 完全版ZIPは予備保管用。`smoke.py` は完全版に含む手動の実API試験用であり、ビルド時には実行しない。ローカル起動にも既存のOAuth環境変数と `RADAR_BASE_URL` が必要。キーや個人データをGitHubへ登録しない。

## 安全設計と制限
- HTTP先は固定の許可リストのみ。任意URL取得・ファイル操作・購入・アカウント操作なし。外部リダイレクトを追わない。XML DTD/ENTITYを拒否。フィード本文は信頼できない外部データとして扱う。
- 座標は小数2桁に丸めて送信。正確な自宅・職場や個人スケジュール、機密は入力しない。コードは永続保存をしないが、プロバイダー・ホスティングのログまで制御できない。ラベルは一般地名のみ。
- 取得時刻はJST、予報/発表/観測の時刻とは別。外部通信失敗・形式異常はUNAVAILABLE/HOLD。空フィードは異常なしと解釈しない。取得結果は最大64キャッシュ、キャッシュTTL原則300秒、為替900秒。降雨判定側は180秒。
- 観測APIはプロセス内で24h最大240通信、毎分最大12通信。降雨判定は別枠で地点カウント300/24h、32/分。いずれも再起動で消えるため永続的な課金・プロバイダー利用上限の保証ではない。自動再試行なし。
- 降雨判定は前版互換。降水確率>40%、降水量>0、雨雪雷コード→AVOID。0<確率<=40、霧、欠測→HOLD。全点0かつ降水なし→NO_RAIN_SIGNAL（レーダー等未確認、走行許可ではない）。

## 参照仕様・出典
- Open-Meteo: https://open-meteo.com/en/docs 、https://open-meteo.com/en/docs/air-quality-api 、https://open-meteo.com/en/docs/geocoding-api 、https://open-meteo.com/ （非商用無料、API利用条件参照）。大気質はCAMS、地名はGeoNamesに帰属。
- 気象庁: https://xml.kishou.go.jp/xmlpull.html 、https://www.jma.go.jp/bosai/rain/ 。配信遅延・停止あり。XML仕様・利用条件を順守。
- RainViewer: https://www.rainviewer.com/api.html 、https://www.rainviewer.com/api/weather-maps-api.html 。Weather data by RainViewer (https://www.rainviewer.com/) を表示。個人・教育向け、カバレッジ・可用性保証なし。
- USGS: https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php
- 日本銀行: https://www.boj.or.jp/about/abouthp.htm 、https://www.stat-search.boj.or.jp/
- 財務省: https://www.mof.go.jp/about_mof/rss/index.html
- 国交省: https://www.mlit.go.jp/page/rssinfo.html
- Frankfurter: https://frankfurter.dev/ （参照レート提供元の条件も参照）
- JARTIC: https://www.jartic.or.jp/service/opendata/ 、ODPT: https://developer.odpt.org/ 、バンダイ: https://www.gashapon.jp/shop/gplus.php
- MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk （1.x FastMCP、streamable-http）

## 検証結果
2026-12-10: Python 77件合格（降雨23、観測30、認証16、新規7＋静的MCP構成1）。構文検査合格。既存のGitHub上の認証ファイル・依存関係・Render設定・認証テストのGit blob SHAと完全版の対応ファイルが一致。MCP SDKは作業環境に未インストールのため、v0.3.0のMCP実起動・ChatGPT接続・観測API実通信は未検証。v0.2.2-auth-testの実接続は成功済み。既存タスク・Council・Auth0・Render設定は変更していない。

## v0.3.1 quality gates
経路予報格子の球面距離15km以内、UTC時間境界、モデル生成時刻未確認の明示。RainViewer最新フレーム20分以内・メタデータ5分以内を評価時点で確認。未来時刻の許容は120秒。閾値は暫定、実測による予報精度改善は未証明。画像判読・警報判定・通信予算・認証・既存雨判定は変更なし。

RainViewerの現行16進数フレームIDと旧数字IDに対応。固定ホスト・固定パス接頭辞・安全な識別子制限は維持。

## v0.3.2-rc1 timeout resilience candidate
- External request socket timeout: 25 seconds (previously 9/10). This is not an end-to-end deadline. DNS, cold start, MCP caller deadlines and sequential bundles are separate.
- Preserve numeric HTTP error codes, distinguish upstream timeout, network error, rejected redirect and oversized body. Log only fixed provider host, HTTP status, classified outcome and elapsed milliseconds. No query strings or bodies in logs.
- No automatic upstream retries, no extra provider requests, no change to authorization, allowlist, redirect refusal, freshness gates, rate caps, or travel safety policy. Prefer individual calls when caller deadline is unknown.
- Recommended caller contract: separate cold-start readiness from observation; allow up to 120 seconds for readiness only where supported; do not interpret a cold-start timeout as upstream failure. Retry once only for transient failures within existing limits; do not retry 400/401/403/404 blindly; respect 429 and provider guidance.
- Candidate only: no production deployment or live provider verification. Full regression and cold/warm live tests required before release.

## v0.3.3-rc1 JMA regional forecast candidate
- New `radar_jma_forecast(area)` for `osaka`, `hyogo_south`, `hyogo_north`; allowlisted JMA official website JSON only, shared request budget and 25-second socket timeout. No key or paid service.
- Short-term forecast only, 6-hour probability windows, publication timestamp checked against 05/11/17 JST routine release with provisional 30-minute grace, retrieval age separately checked. Reject stale or future reports, invalid region/schema/intervals. A web JSON endpoint is not a guaranteed public API contract. No hourly interpolation, no claim of rain absence or route clearance.
- Existing 12 tools remain unchanged in behavior; new tool is additive. Open-Meteo retained, no automatic retries or switch that hides errors. JMA XML/RSS and non-weather functions unchanged. Caller/tool refresh, real JMA connectivity and warning/radar verification still required. Candidate, not deployed.

## v0.3.4-rc1 general news candidate
Private RSS headline reading only; no publication, full article collection or paid fallback. Five publisher-listed feeds: nippon.com News (general), ITmedia NEWS domestic and science, Mynavi work/life and sports. Official directories: https://www.nippon.com/ja/rss_list/ https://www.nippon.com/ja/copyright/ https://corp.itmedia.co.jp/media/rss_list/ https://corp.itmedia.co.jp/media/image/ https://news.mynavi.jp/top/notice/rss/ . Default digest uses 3 feeds, shared existing observation budget, 48-hour freshness with timezone-aware dates, exact normalized title/URL dedup, max 3 per category (2 unclassified), max 6 general publisher or 3 each specialist. No official-feed filler; report missing fields and partial failures. Keyword category heuristics and source diversity are not editorial ranking or proven nationwide coverage. NHK/Yahoo/other feeds pending availability and terms verification; no bypass. Live feed access and full regression not yet verified. Existing weather, economics, earthquake and other tools retained. Candidate only.
