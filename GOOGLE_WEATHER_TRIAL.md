# Google Weather 取得試験（手動のみ）

大阪・兵庫の公開地点を指定し、今の時間帯から6時間分を比較する。試験用スクリプトはサーバーや自動判定に接続しない。走行可否の判断、定期実行、本番でのデモキー利用は対象外。

## 手順

1. このブランチのルートで Python 3.11 以降の対話端末を開く。標準ライブラリだけで動く。
2. python3 -m unittest discover で模擬応答の試験を行う。Googleへの通信はない。
3. python3 google_weather_trial.py を実行。まず公開地点1件（例 34.69 135.50 osaka）を入力して空行で確定。区域は osaka、hyogo_south、hyogo_north から自身で選ぶ。区域の自動照合はしない。
4. 非表示の入力欄に限りマップデモキーを入力する。標準キーを自動識別できないので課金アカウントに紐づくキーを使わない。コード、引数、チャット、実行ログに残さない。
5. 正常なら最大4地点で再実行できる。入力順の地点番号を参照する。比較結果の保存や転載はしない。

1回にGoogleへ重複除外後最大4リクエスト。上限は実行ごとで日次制限はGoogle側。緯度経度は小数2桁。キーはGoogleの固定HTTPS宛のヘッダーのみ。転送・再試行なし。Google取得失敗で試験停止。403は利用資格・キー設定、429は割り当てを確認。課金切替は行わない。

Google成功時にOpen-Meteoへ最大4件、気象庁へ最大3区域の追加照会。Open-Meteoは前1時間の値を終了時刻で対応付ける。気象庁の6時間値は参考表示のみ。分単位の雨雲・警報・路面は確認しない。

- https://developers.google.com/maps/documentation/weather/hourly-forecast
- https://developers.google.com/maps/documentation/weather/policies
- https://open-meteo.com/en/docs
- https://www.jma.go.jp/bosai/forecast/

## 試験専用の環境変数（任意）

対話端末で python3 google_weather_trial.py --demo-env を実行したときだけ GOOGLE_WEATHER_DEMO_KEY を参照する。シークレット管理機能から試験プロセスだけに渡す。値をコマンド行やソースに書かない。読み取り時に子プロセスの環境から削除するが、親の環境には影響しない。未設定なら通信しない。GOOGLE_WEATHER_API_KEY は参照しない。Render本番への設定不要。
