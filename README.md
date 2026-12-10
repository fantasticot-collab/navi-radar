# Navi Radar 0.2.2-auth-test
認証試験専用。観測機能なし。公開MCPはOAuth必須。Councilは変更しない。
Render Free: Build `pip install -r requirements.txt && python -m unittest discover -v` / Start `python server.py` / Health `/health`。
環境変数: OAUTH_ISSUER（既存Auth0発行元）、OAUTH_AUDIENCE（実際のRender URL + /mcp）、ALLOWED_USER_ID（許可ユーザーのsub）。Render以外は RADAR_BASE_URL も必要。
Auth0ではRadar専用のRegular Web ApplicationとAPIを使用。APIのIdentifierは実際のURLに一致させる。RS256、read:radar、専用Applicationのユーザー委任アクセスを設定。ChatGPTの表示したコールバックURLを正確に登録。トークンエンドポイントの認証方式はApplicationに合わせる。秘密値をGitHubに登録しない。
合格条件: /health が200、未認証 /mcp が401、OAuth接続後 radar_status がok。外部観測APIは呼び出さない。ローカル認証試験のみ実施、MCP起動・実Auth0結合は未検証。
