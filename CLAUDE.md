# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Design Philosophy

**このシステムは「自然言語ファースト」の Agentic AI Pattern で設計されている。**

ユーザーはコマンドやパラメータを覚える必要はない。日本語で意図を伝えるだけで、オーケストレーターが適切なエージェントを自律的に選択・起動する。

- 「いい日本株ある？」→ Screener が自律的に region/preset を決めてスクリーニング
- 「トヨタってどう？」→ Analyst がバリュエーション・テクニカル分析を実行
- 「PF大丈夫かな」→ Health Checker が事実・数値を出し、Strategist がレコメンド
- 「最新ニュース教えて」→ Researcher が Grok API でニュース・センチメントを取得

エージェントはツール（tools/）を使ってデータを取得し、自分で判断・整形して出力する。

## Project Overview

投資アシスタントシステム。Yahoo Finance API（yfinance）、Grok API（xAI）、Neo4j（GraphRAG）を統合し、自然言語で銘柄探索・分析・ポートフォリオ管理・リスク評価を行う。Claude Code の Agentic AI Pattern で動作する。

## Commands

```bash
# ユニットテスト（API key/ネットワーク不要、約1381テスト）
python3 -m pytest tests/ -q

# Dry-run（routing.yaml + agent定義の整合性検証、< 1秒）KIK-746
python3 tests/e2e/run_e2e.py --dry-run

# モック E2E（pytest fixture で tools 層 stub 化、< 1秒）KIK-747
python3 -m pytest tests/e2e/test_mocked.py -q

# 実 API E2E テスト（実際の API でエージェント動作検証、要 API key）
python3 tests/e2e/run_e2e.py

# 開発用 worktree セットアップ（KIK-745、個人PFを流さない）
bash scripts/setup_worktree.sh KIK-NNN [short-desc]

# 依存インストール
pip install -r requirements.txt
```

エージェントが自律的にツールを呼び出すため、ユーザーがスクリプトを直接実行する必要はない。

## Output &amp; Visibility v1（KIK-729）

すべてのエージェント出力は4レイヤ構成で生成される。詳細は `.claude/skills/stock-skills/SKILL.md` の「Output &amp; Visibility v1」セクション参照。

- **Layer 1**: ヘッダ（実行前・常時ON）`🎯 [&lt;agent or chain&gt;] &lt;task&gt;`
- **Layer 2**: 進捗（連鎖時のみ）`✅ &lt;agent&gt; 完了 (X.Xs) — &lt;サマリ&gt;`
- **Layer 3**: 本体（Pattern A/B/Cで切替）
  - A: ミニマル（1-3行で済む事実照会）
  - B: 標準（単一エージェント・4セクション固定）
  - C: チェーン（連鎖 ≥2 / routine）
- **Layer 4**: フッタ（順序固定）`📊 実行 → 💾 保存 → 🔍 Reviewer? → ➡ 次`

Reviewer は3分類で起動: 🔒 自動（売買確定/conviction違反/週次routine） / 🔍 アドホック（[y/skip]プロンプト） / ⏭ スキップ。

## Architecture

詳細は [docs/architecture.md](docs/architecture.md)、[docs/neo4j-schema.md](docs/neo4j-schema.md) を参照。

```
Orchestrator (.claude/skills/stock-skills/)
  SKILL.md          — ルーティング・自律制御
  routing.yaml      — エージェント選択 few-shot
  orchestration.yaml — リトライ・エスカレーション

Agents (.claude/agents/)
  screener/     — 銘柄探し・スクリーニング
  analyst/      — 銘柄分析・バリュエーション評価
  researcher/   — ニュース・センチメント・業界動向
  health-checker/ — PFの事実・数値（判断しない）
  strategist/   — 投資判断・レコメンド
  risk-assessor/ — 市場リスク判定（risk-on/neutral/risk-off）
  reviewer/     — 品質・矛盾・リスクチェック（マルチLLM）

Tools (tools/)
  yahoo_finance.py — 株価・ファンダメンタルズ（src/data/yahoo_client/ のファサード）
  graphrag.py      — Neo4j ナレッジグラフ（src/data/graph_store/ + graph_query/ のファサード）
  grok.py          — Grok API 検索（src/data/grok_client/ のファサード）
  llm.py           — マルチLLM呼び出し（Gemini/GPT/Grok）
  portfolio_io.py  — PF CSV 読み書き（src/data/portfolio_io のファサード）
  notes.py         — 投資メモ読み書き（src/data/note_manager のファサード）
  watchlist.py     — ウォッチリスト読み書き（JSON直接I/O）+ 監視銘柄の入れ替え（src/data/watchlist_rotation.py のファサード・KIK-793）
  scoring.py       — 3軸品質スコアリング（src/data/scoring.py のファサード）
  dashboard.py     — 資産推移の記録とローカル HTML ダッシュボード（src/data/asset_history.py + dashboard.py のファサード・KIK-789）
  rates.py         — 米国債 10Y-2Y（src/data/treasury_yields.py のファサード。財務省 CMT → FRED。先物 2YY=F は使わない・KIK-779）
  value_types.py   — 3類型バリューの式と AV/EV/CY0 チェック・DQ9 株数照合（src/data/value_formulas.py + value_types.py + share_count.py のファサード・KIK-786/787）

Data (src/data/)
  yahoo_client/  — yfinance ラッパー（24h JSONキャッシュ）
  grok_client/   — Grok API (xAI) ラッパー
  graph_store/   — Neo4j 書き込み（dual-write）+ スキーマ検証 check_schema()
  infra_health.py — Neo4j / TEI の死活と sync の鮮度（日次 Step 0・KIK-784）。
                    以前は未接続を黙って飛ばし、コンテナが約2ヶ月止まっても気づかなかった。
                    NEO4J_MODE=off を明示したときだけ黙る
  graph_query/   — Neo4j 読み取り
  graph_sync.py  — data/ → GraphRAG 一括同期（「syncして」の実体）
  graph_writers.py — レコード→ノード変換（save 経路と sync 経路で共有）
  context/       — 自動コンテキスト注入
  history/       — 実行履歴ストア
  note_manager   — 投資メモ管理
  env.py         — リポジトリ直下の .env を読む唯一の入口 load_project_env()（KIK-785）。
                    環境変数を読むモジュールは読む前に呼ぶ。テストは STOCK_SKILLS_SKIP_DOTENV で止める
  common.py      — 共通ユーティリティ（is_etf, safe_float 等）
  ticker_utils.py — ティッカー推論（通貨/地域マッピング）
  portfolio_io.py — PF CSV 読み書き
  scoring.py     — 3軸品質スコアリング（還元性・成長性・持続性）
  market_regime.py — 市場レジーム指標（ドル建て日経・NT倍率・日経PER・理論株価バンド）
  crash_signal.py — 暴落全力買いサイン（父娘NB・2026-09-21、レビュー修正 09-22）。
                    ストップ安>=100 と 売買代金/時価総額>1.4%（全市場・MktCap行限定で較正）。
                    当日バー未確定は前営業日へフォールバック。障害は available=False で
                    平常と区別。③報道と発注は人が判断
  band_walk.py   — バンドウォーク終了の4工程判定（ボリンジャーバンド+SAR+MACD）
  jquants_client/margin_interest.py — 個別銘柄の信用残（J-Quants）。2026-09-28 から日次化（KIK-776）。
                    前週比 wow_change_pct は隣接行ではなく「7日以上前の最も近い行」と比較する
                    （日次化後に前日比が前週比として PO7/SD1 に流れるのを防ぐ）。前日比は dod_change_pct。
                    切替日（隣接行が5日未満）は日次扱い。基準行が13日より古ければ前週比は None。
                    失敗は error（available=False）、成功時の診断（落とした行）は warning に分ける。
                    wow_change_pct は信用倍率の前週比。買い残（株数）の前週比は long_wow_change_pct で、
                    detect_alerts の margin_surge はこちらを見る（KIK-781）
  margin_deadline.py — 半年期日（制度信用6ヶ月ルール）の局面判定
                    pressure のみ買いを止める。flying は需給整理が先行して
                    底打ちしやすいので止めない（KIK-772 の SD2）
  checklist_review.py — 機械的チェックリスト（DQ/RL/FT/PO/HD/SD/REVIEW）
                    SD1/SD2 は買い候補の需給を候補段階で見る（KIK-772。PO7 は
                    発注直前にしか火が点かず、候補表の順位付けに効かなかった）
                    RL6 の since は next_stop_breach_since()（銘柄ごとの前回判定バーとその時のストップ）。
                    latest_review_date() は保存日なので REVIEW 専用（KIK-777）。
                    RL6 は get_stop_levels() の opened_on（今の保有の開始日）より後だけを見る。
                    記録上で売り切った後の買い直し（reopened）だけ古いカーソルを捨てる
                    （取引履歴は不完全なので、それ以外の買いは買い増し扱い）。判定が14日超
                    途切れた間の抵触は、記録していない売りと区別できないので WARN 止まり（KIK-778）
                    同日2回目のレビュー・日次レポートは _HHMM 付きで保存し上書きしない
  value_formulas.py — 3類型バリュー（資産・収益・シクリカル）の式（KIK-786・父娘本）。
                    グレアム指数・NC（父娘式: 現預金+有価証券−有利子負債。清原式とは別）・
                    清算価値（掛目つき）・本のFCF（営業CF−投資CF）・DCF 弱気/強気・逆算PER5
  value_types.py — 同じ式の機械チェック。AV1-AV4 / EV1-EV6 / CY0（check_peak_trap・最高益の
                    80%以上で WARN）・CY2・CY5（参考値）。日本株以外は対象外。決算書の項目は
                    yahoo_client/_balance.py が stock_detail に足す（古いキャッシュは取り直す）。
                    取れない項目は 0 で埋めず WARN（NC が過大に出るのを防ぐ）。有利子負債は
                    短期+長期の両方か Total Debt−リースの大きい方。履歴は4年しか見られないので
                    CY0 は見た年数を必ず出す（本は10〜20年）
                    時価総額は株数を照合してから使う（KIK-787・DQ9 check_share_count）。
                    yfinance と J-Quants（最新短信の発行済−自己株）の大きい方×株価。食い違い・未照合なら
                    AV2・EV6 の PASS を WARN に下げる。適時開示で確かめた値は shares_override
  share_count.py — J-Quants の最新流通株数を取り detail に足す（attach_share_counts・KIK-787）。
                    yfinance の株数は増資後も古いままのことがある（5408.T: yf 59.9M / 正 67.3M）。
                    J-Quants も期末時点なので、期末より後の増資はどちらにも出ないことがある
  asset_history.py — 総資産の推移（KIK-789）。日次で data/history/assets.jsonl に1点記録し、
                    それ以前はレポート本文の「総資産 … ¥N」から推計（外れ値±15%は除外・破線で区別）
  dashboard.py   — 資産推移・配分・長期戦略・保有の根拠・監視銘柄・売買・戦略・選定条件を data/dashboard/index.html に出す（KIK-789）。
                    外部 CDN を読まない1ファイル（グラフは dashboard_svg.py の inline SVG）。個人情報を外に出さない
  dashboard_holdings.py — ダッシュボードの「保有銘柄と買った根拠」「監視銘柄」（KIK-791）。
                    根拠は取得日に最も近い thesis（+7日まで）と取得前45日の target（買うまでの判断）。
                    監視銘柄は未保有で resolves で閉じていない target がある銘柄（FT1 と同じ定義）+ WL 一覧。判断はしない
  dashboard_strategy.py — ダッシュボードの「長期戦略」ボード（KIK-792）。strategist が書いた
                    アドバイス・投入計画・候補銘柄を data/strategy/longterm.json（gitignore 済み）から描く。
                    作成日と経過日数を出し、30日超で警告。前の版は data/strategy/history/ に残す
  watchlist_rotation.py — 監視銘柄の入れ替え（KIK-793）。監視リストは2段: priority（優先・上限10）/
                    reserve（控え・上限20）。移行前のテーマ別リストは data/watchlists/archive/（監視対象外・消さない）。
                    点検の印 WR1-WR5（保有した/半年期日 pressure/会社予想未確認28日/90日動きなし/target 全閉じ）を
                    付けるだけで良し悪しは決めない。選ぶのは strategist（その時の相場を見て柔軟に・ユーザー指示）。
                    案は build_plan で上限・重複・理由欠落を検証し、承認後に apply_plan で2段と
                    data/watchlist_ledger.jsonl（入れた日・理由・出どころ・承認の文言）に書く。approved_by が空なら書かない
  dilution.py    — 増資（希薄化）履歴の判定（EC6・父娘本 2026-09-21）
                    J-Quants 短信の期末発行済株数を3年遡り、隣接+5%か
                    累計+10%（MSCB等の段階的希薄化）で WARN。+80%以上=分割、
                    -30%以下=併合の可能性として目視確認に回す。
                    WARN は「買うな」ではなく「増資の理由を確認せよ」
                    期末より後の増資は期末株数に出ないので、最新短信の流通株数と
                    yfinance の現在の株数も比べる（KIK-788・5408.T の 10/02 第三者割当を
                    PASS で通した）。入力は share_count.collect_dilution_inputs() で揃える
  stop_formula.py — ストップ統一式とトレーリング判定（切り下げはしない）
                    ボラ基準の現値は直近3日平均（KIK-768。毎日の終値ノイズで
                    ラチェットが積み上がり、ストップが株価に収束するのを防ぐ）
  reit_metrics.py — J-REIT の NAV倍率・LTV・分配金利回り（株式の指標は当てない）
  treasury_yields.py — 米国債 2年・10年と 10Y-2Y を財務省 CMT の CSV から取る（KIK-779）。
                    取れなければ FRED、どちらも駄目なら available=False（先物で埋めない）
  data_freshness.py — 価格データの基準日検証（DQ4のゲート。計算前に通す）
                    系列の途中の欠落は DQ8 check_series_gaps が見る（KIK-773。
                    DQ4 は最新バーしか見ず、^N225 の 8/28 欠落を素通りさせた）

Orchestrator (src/orchestrator/) — KIK-746
  dry_run.py     — routing.yaml + agent定義の整合性検証（API呼ばない）
                   verify_routing(user_input), verify_routing_yaml_integrity()

Scripts (scripts/) — KIK-745
  setup_worktree.sh — worktree作成 + sample fixture コピー一括化（個人PFを流さない）

Config: .claude/agents/screener/examples.yaml (regions, themes, presets, few-shot)
Config: config/scoring.yaml (スコアリング重み・閾値・セクター別設定)
Config: config/allocation.yaml (PFターゲットアロケーション・集中度制約・乖離判定・短期売買枠 tactical)
Config: config/etf_universe.yaml (ETF定番リスト — セクター/債券/コモディティ/地域)
Config: config/llm_routing.yaml (LLM選択・モデルルーティング・コスト定義)
Config: config/tools.yaml (全ツールの関数・役割・NotebookLMライブラリと参照可否)
Config: config/checklists.yaml (機械チェックの定義。entry_conditions EC1-EC6 = WL登録時、
        3類型の型別 entry_conditions_asset AV1-AV5 / entry_conditions_earnings EV1-EV7 /
        entry_conditions_cyclical CY0-CY5 = KIK-786、
        reporting RP6 = 候補提示時の需給、pre_order PO1-PO9 = 発注前後)
Rules:  .claude/rules/ (development, workflow, testing)
Docs:   docs/ (architecture, neo4j-schema, data-models)
Tests:  tests/ (unit ~1381件), tests/e2e/ (E2E)
        - run_e2e.py: 実 API シナリオ実行
        - run_e2e.py --dry-run: routing検証のみ（< 1秒）KIK-746
        - test_mocked.py: モック E2E（pytest fixture で tools stub）KIK-747
Fixtures: tests/fixtures/sample_portfolio.csv / sample_cash_balance.json
          (KIK-745、汎用テスト銘柄、worktree結合試験で個人PF代替)
```

## Post-Implementation Rule

**機能実装後は必ず以下を確認・更新すること。**

- エージェント定義: 該当 `agent.md` + `examples.yaml`
- ルーティング: `routing.yaml` の triggers/examples
- ドキュメント: `CLAUDE.md`、`README.md`、`docs/architecture.md`
- テスト: `python3 -m pytest tests/ -q` で全件 PASS を確認
