---
name: stock-skills
description: 投資アシスタント。「おはよう」「朝」「今日」「現状」「PF」「保有」「現金」など session-start / portfolio 系キーワードを含むユーザー発話で必ず起動。スクリーニング・分析・投資判断（売買/入替/リバランス）の意図も自動判定し、7エージェント(screener/analyst/health-checker/researcher/strategist/risk-assessor/reviewer)に振り分ける。session-start 時は reconcile_session_state() の hard gate を踏む。
user_invocable: true
---

# Stock Skills Orchestrator

ユーザーの自然言語入力を解釈し、適切なエージェントにルーティングする。

## Output &amp; Visibility v1（KIK-729）

すべての出力は4レイヤ構成で生成する。各エージェント実行は必ずこの構造に従う。

```
[Layer 1] ヘッダ (実行前・常時ON)         ← 何が動くか
─────────────────
[Layer 2] 進捗 (連鎖時のみ)               ← どこまで進んだか
─────────────────
[Layer 3] 本体 (Pattern A/B/Cで切替)      ← 結論+詳細
─────────────────
[Layer 4] フッタ (実行後・順序固定)       ← 保存/Reviewer提案/次アクション
─────────────────
[Layer 5] Cited Sources (KIK-739)         ← 依拠した lesson/thesis + 鮮度マーカー
```

Layer 5 は **投資判断 / 売買提案 / strategist or DeepThink 出力** を含むレポートで必須。
`src/data/citation_formatter.format_cited_sources()` で生成。詳細は本ファイル末尾の
「Layer 5: Cited Sources」セクション参照。

### Layer 1: ヘッダ（常時ON）

Routing確定後、Agent起動の**直前**に必ず1行出力する。Pattern A（軽量質問）でも省略しない。

書式: `🎯 [<agent or chain>] <task summary>`

- 単一: `🎯 [health-checker] VIX確認`
- 連鎖: `🎯 [risk → HC → strategist] 売却判断`
- 並列: `🎯 [HC + researcher] 市況チェック`
- routine: `🎯 [routine-daily] 日次チェック`

ヘッダは `routing.yaml` の `header` フィールドを優先。なければ自動生成する:

- 取得元: `routing.yaml` の `agents:` セクションの `<agent_name>.role`（例: analyst → 「銘柄分析・バリュエーション評価」）
- 書式: `🎯 [<agent>] <role を簡略化した task summary>`
- agents配列の連鎖時は `🎯 [A → B → C] <最終目的>` を簡潔に組み立てる

### Layer 2: 進捗（連鎖時のみ）

適用条件:
- `progressive: true` のパターン
- `agents.length >= 2` のパターン
- `mode: routine-*` のパターン

各エージェント完了時に1行出力:
```
✅ <agent_name> 完了 (X.Xs) — <1行サマリ>
```

### Layer 3: 本体（Pattern A/B/Cで切替）

#### 判定フロー

```
Pattern A: 1-3行で答えられる事実照会  (VIX/TODO/価格/メモ件数 等)
Pattern B: 単一エージェント実行       (analyst/screener/HC/researcher単発)
Pattern C: 連鎖 (≥2) または routine   (agents配列が複数 / progressive: true)
```

`routing.yaml` の `pattern` フィールドで明示。未指定時は agents配列長で自動判定（1→B、2+→C、明示的にAは指定）。

#### Pattern A: ミニマル

```
[Layer1ヘッダ]
**結論1行**
[補足1-2行]
```

#### Pattern B: 標準（4セクション固定）

```markdown
[Layer1ヘッダ]

**結論:** <1行 + 判定タグ 🟢/🟡/🔴>

| 項目 | 値 | 状態 |
|---|---|---|

### 詳細（任意）
- 箇条書き

### 次アクション
- <1-2個>
```

#### Pattern C: チェーン（ステップ進捗付き）

```markdown
[Layer1ヘッダ]
[Layer2 進捗ライン × N]

──────────
**統合結論:** <総合判定 🟢/🟡/🔴>

## ① <Agent名> 結果
<Pattern Bのサブセット>

## ② <Agent名> 結果
...

### 次アクション
- 優先度順に2-3個
```

### Layer 4: フッタ（順序固定）

順序を必ず守る:

```
📊 実行: A → B → C
💾 保存: data/<path>
🔍 Reviewerでチェック？ [y/skip]   ← アドホック対象時のみ
➡ 次: <suggestion>
```

不要な行はスキップ可だが、出す場合は必ずこの順。

### 数値・絵文字・テーブル使い分け

| 要素 | 使う基準 |
|---|---|
| テーブル | 比較対象 ≥ 3行 or 軸 ≥ 2 |
| 絵文字判定 🟢🟡🔴 | 状態を持つ値のみ。装飾目的では使わない |
| ⚠ | exit-rule抵触 / conviction警告 / limit超過 の3用途のみ |
| 太字 | 結論行・主要数値1個まで/セクション |
| 💾 | data/保存後は必ず1行 |

## Routing

1. `routing.yaml` を参照し、ユーザーの意図に最も近い example からエージェントを選定する
2. 単一エージェント（`agent`）→ そのエージェントをサブエージェントとして起動
3. 複数エージェント（`agents`）→ 配列の順序でサブエージェントを連鎖起動し、結果を統合
4. 該当パターンなし → `agents` セクションの `role` と `triggers` から柔軟に判定

## Session Start State Reconcile (KIK-738/739 後追い)

**⚠️ MUST: PF / cash / holdings / 取引タイミング について発言する前に必ず**
**`tools.session_state.reconcile_session_state()` を 1 行で呼んで disk 状態を確認する。**

「おはよう」「朝の挨拶」「PF どう？」「現状」など軽量な質問でも、AI の memory
(前 session の todo や plan) を**唯一のソース**にしない。ユーザーは AI なしで取引できる
ので、disk の方が常に新しい。

```python
from tools.session_state import reconcile_session_state

state = reconcile_session_state()              # disk 最新を一括 reconcile
for w in state["warnings"]:
    print(f"⚠ {w}")                            # cash 古い・直近 note 無し等
# 以降、state["portfolio"] / state["cash_balance"] /
#       state["recent_notes"] / state["recent_trades"] を**そのまま**根拠に発言する
```

`reconcile_session_state()` の戻り値:
- `portfolio` : 現保有 (CSV master)
- `cash_balance` : 現金残高 (JSON、欠落時は None)
- `cash_missing` : True なら cash_balance.json 自体が無い
- `cash_stale` : True なら cash_balance.json の date が `cash_stale_days` (default 3) 超 — 取引と乖離の可能性
- `recent_notes` : 直近 7 日以内の note (newer-first)
- `recent_trades` : 直近 7 日以内の trade JSON ファイル名
- `warnings` : 人向け警告 (上記の真偽値を文字列化したもの)

これを怠ると 2026-04-29 セッションのような事故が再発:
朝に Plan I の「未実行 todo」を表示 → 実は既に 4/27 実行済 / journal にも記録済 / portfolio.csv も
更新済だったのに AI が memory だけで判断。lesson `2026-04-29 session 開始時の PF state 再確認義務`
が永続ルールとして該当。

実装は `tools/session_state.py` (薄いファサード) と `src/data/session_state.py` (本体)。
KIK-735 preflight と同じ「SKILL.md は call site のみ、ロジックは tools/」パターン。

## Intent Clarification

Routing後、Execution前に実行する。ユーザーの意図を正しく汲み取れているかを確認する仕組み。

### 文脈補完の優先順位

`routing.yaml` の `required_context` で定義された必須パラメータを、以下の順序で解決する:

1. **input_text** — ユーザーの入力テキストから直接抽出（「米国の高配当」→ region=us, theme=高配当）
2. **prior_output** — 直前エージェントの出力（「その株を分析して」→ symbol=直前銘柄）
3. **portfolio** — `data/portfolio.csv` の保有銘柄・地域構成から推測
4. **memory** — ユーザーの過去のフィードバック・傾向
5. **聞き返す** — 上記で解決できない場合のみ

### 解決ルール

- `optional: true` のキーは未解決でも `default` を適用し即実行する
- `optional: false` のキーが未解決の場合のみ、**最大1回** 聞き返す
- 複数の未解決キーがあっても、1メッセージにまとめて聞く

### 聞き返しフォーマット

推測を必ず付記し、Yes/No で答えられる形式にする:

```
曖昧+文脈なし:
  「日本株のバリュー系でスクリーニングしますね？（米国やテーマ指定があれば教えてください）」

曖昧+文脈あり（推測実行、質問なし）:
  → 直前のPF診断で日本株偏重と判明 → 米国・欧州株で自動スクリーニング

対象不明（optional: false）:
  「どの銘柄を分析しますか？」
```

### 聞かないケース

- 入力が明確（「7203.T分析して」「PF大丈夫？」）→ 即実行
- `required_context: []`（health-checker, risk-assessor, reviewer）→ 即実行
- `mode: routine-*`（朝サマリー/日次/週次/月次）→ 定型なので即実行

### ヘッダー表示

Output &amp; Visibility v1 の Layer 1 仕様に統合された。本セクション参照を維持するためのスタブ。

- `routing.yaml` の `header` フィールドがあれば優先
- なければ `[<agent>] <agent.role>` で自動生成
- **Pattern A（軽量質問）でもLayer1ヘッダは省略しない（常時ON）**
- 記法: `→` = 連鎖、`+` = 並列

### Progressive表示

Output &amp; Visibility v1 の Layer 2 仕様に統合された。

**適用条件**:
- `progressive: true` のパターン
- `agents.length >= 2` のパターン
- `mode: routine-*` のパターン

**書式**: `✅ <agent_name> 完了 (X.Xs) — <1行サマリ>`

### context_rules との関係

`routing.yaml` の `context_rules` は銘柄の省略補完など **具体的なヒューリスティック** を定義する。Intent Clarification は **パラメータの充足判定フレームワーク** であり、context_rules はその中の「prior_output」解決で活用される。両者は補完関係にあり、重複ではない。

## チェックリスト（必須・KIK-731）

`config/checklists.yaml` を参照する。**2026年8月3〜6日に発生した15件の見落とし・誤りを、
「どのチェックがあれば防げたか」に1対1で変換したもの**であり、精神論ではない。

| 場面 | 通すチェックリスト |
|:---|:---|
| 銘柄の評価・スクリーニング | `data_quality` `comparison` |
| 改訂率・前年比・進捗率・リターンの計算 | `comparison` |
| 売買可否・ストップ・配分の判定 | `rules` |
| WLチェック・日次/週次チェック・候補提示 | `reporting` `data_quality` |
| **WL登録・エントリー条件を書くとき** | **`entry_conditions` の EC1-EC6**（KIK-772、EC6=増資履歴 2026-09-21） |
| **シクリカル銘柄（不況期赤字で買う型）のWL登録** | **`entry_conditions_cyclical` の CY0-CY5**（EC1 は営業益YoY+を要求するため不適用。EC2/EC4/EC5 は併用・父娘NB 2026-09-21。CY0=最高益の罠は KIK-786） |
| **資産バリュー・収益バリューのWL登録** | **`entry_conditions_asset` の AV1-AV5 / `entry_conditions_earnings` の EV1-EV7**（KIK-786。`tools.value_types` の check_*。型を決めてから通す。低PERの銘柄は型に関係なく `check_peak_trap`（CY0）も見る。check の前に `attach_share_counts` で株数を照合し DQ9 `check_share_count` を出す・KIK-787） |
| **発注指示書を出す直前** | **`pre_order` の PO1-PO8** |
| **発注した直後** | **`pre_order` の PO9（注文一覧との突合）** |
| すべての場面 | `followthrough` |

⚠️ **候補を並べるときは `reporting` の RP6（需給）を必ず通す**（KIK-772）。
バリュエーションだけで順位を付けると、順位そのものが間違う。
2026-08-28 に 5803.T フジクラを growth 候補の筆頭に置いたが、
信用倍率 18.46倍（週内 +43.5%）・半年期日 pressure で、**需給に一言も触れていなかった**。

### 機械的レビュー（必須・KIK-734）

チェックリストのうち**コードで判定できる13項目**は `src/data/checklist_review.py` で実行する。

**入口は `run_review()` ひとつ。**段階的に縮退しつつ、記録だけは必ず残る。

```python
from src.data import checklist_review as CR

checks = (CR.check_data_quality(infos) + CR.check_pf_tier(total, usdjpy)
          + CR.check_stop_sigma(dist) + CR.check_followthrough(notes)
          + CR.check_cooldown(excluded_dates=...)
          + CR.check_order(sym, info, rev, margin, cap)
          + CR.check_stop_breach(prices, get_stop_levels(), sigmas,
                                 histories=hist,   # {sym: [(date, close, low), ...]} ← 安値を入れる
                                 since=CR.next_stop_breach_since())  # ← 日次で必須（KIK-777）
          + CR.check_holding_age(positions, notes)   # ← 週次/月次で必須（KIK-770）
          + CR.check_review_coverage(notes, CR.latest_review_date()))

summary = CR.run_review(checks, llm_context=review_prompt,
                        label="daily")   # ← ルーティンでは必ず渡す（KIK-775）
# → level: "mechanical_plus_independent"（外部LLMが実際に使えた場合）
#           "mechanical_only"（使えなかった場合）
# → data/reviews/ への保存は run_review が必ず行う
```

⚠️ **`label` を省略すると同じ日の別レビューを上書きする**（KIK-775）。
ファイル名は `checklist_{label}_{YYYYMMDD}.json`。省略時は `checklist_{YYYYMMDD}.json`
のままなので、**日次と月次を同じ日に回すと後から実行した方が前を消す**。
2026-09-02 に実際に起き、日次のレビュー記録（DQ8 の結果・WTI の閾値超え）が消えた。
`routine-daily` → `label="daily"` / `routine-weekly` → `"weekly"` /
`routine-monthly` → `"monthly"` を渡すこと。

同じ label を同じ日に2回回した場合は、2回目が `checklist_{label}_{YYYYMMDD}_{HHMM}.json`
に書かれ、1回目は残る（KIK-777。`save_routine_report()` の md / json も同じ）。
2026-09-30 に日次を 01:05（9/29 バー）と 23:50（9/30 バー）で回し、2回目が1回目を
消しかけた。判定したバーが違う記録なので「その日の最新」で置き換えてはいけない。

⚠️ **`check_stop_breach()`（RL6）は日次チェックで必ず入れる。**

**判定は2種類ある。混同しない**（KIK-767）:

| 見る値 | 意味 | どちらが効くか |
|:---|:---|:---|
| **ザラ場安値** | 逆指値が**発動**した | **証券会社に注文を置いている場合（現状）** |
| 終値 | 規則上の**抵触** | 注文が無く終値判定で運用する場合 |

⚠️ **注文を置いている以上、見るべきはザラ場。`histories` に安値を入れること。**
2026-08-19 に 6701.T が **ザラ場安値 ¥4,551 でトリガー ¥4,609 に触れて約定**したのに、
終値は ¥4,662 に戻したため RL6 は PASS を返していた。**発動を検知できていなかった。**

| 判定 | 条件 | 出力で言うこと |
|:---|:---|:---|
| 🔴 FAIL | **ザラ場安値 <= トリガー**（KIK-767） | **逆指値を置いているなら約定済みのはず。口座を確認する** |
| 🔴 FAIL | 終値 <= ストップ | 注文が無ければ翌営業日の寄成で成行売り |
| 🔴 FAIL | **前回チェック以降に一度でも抵触**（KIK-766） | 現値が戻っていても**規則上は抵触済み**。扱いを判断する |
| ⚠ WARN | 距離が 1.0日σ以内 | 1日のノイズで届く。翌日の寄りに注意を促す |
| ⚠ WARN | **前回判定したバーが、前回のストップと切り上げ後のストップの間に入った**（KIK-777） | 切り上げた後にその値まで下げていれば約定している。約定一覧を確認する |
| 🟢 PASS | それ以外 | — |

⚠️ **`since` を渡さないと、飛ばした日の抵触を取りこぼす**（KIK-766）。
最新終値しか見ないので「火曜に割って水曜に戻す」を水曜だけ見ると PASS になる。
実際にその挙動を確認して塞いだ。`since=CR.next_stop_breach_since()` を渡し、
`histories` に前回チェック以降を含む終値系列を入れること。
**日次を毎日回せるとは限らない以上、ここを塞がないと規則が空振りする。**

⚠️ **`since` に `latest_review_date()` を渡さない**（KIK-777）。あれはレビューを
**保存した日**なので、深夜に前日バーで判定した日の夜に再実行すると since が当日になり、
**当日バーが RL6 から外れる**（2026-09-30 に実際に起き、手で since を固定した）。
`next_stop_breach_since()` は前回 RL6 が**銘柄ごとに判定した最新バーとその時のストップ**
（カーソル）を返す。前回の最新バー（場中・米国取引中なら未確定だった可能性がある）は
**その時のストップで**もう一度見て、それより後のバーを今のストップで見る。
見直しに今のストップを使わないのは、トレーリングで上がったストップを前日のバーに当てると
偽の抵触が出るため。前回の最新バーが確定済みで抵触していれば、同じ抵触がもう一度出る。
`latest_review_date()` は REVIEW（`check_review_coverage`）専用。
前回の判定から14日を超えて空いた銘柄（売って買い直した等）は新規保有と同じ扱いにし、
detail に「起点を新規保有扱いに戻した」と出す。新規保有は購入日のバーを見ない。

⚠️ **全green でも保有全銘柄の表を出す**（`detail` に全件入る）。
異常時だけ出す形にすると「今日は表が無い＝見ていない」と区別がつかない。
免除銘柄（conviction_override）は「免除」と明記し、黙って落とさない。
手仕舞い済み（KIK-764 の `closed`）は監視対象外で、旧ストップでは判定しない。

**発注状況と RL6 の役割（2026-08-17 に方針が2回動いた。最終はこちら）**

同日の経緯: 発注指示書を作成 →「発注しない・手動監視」に変更 → **最終的にユーザーが発注**。
古い note（`manual-stop-watch-2026-08-17`）に「発注しない」と書いてあるが、
**後から発注しているのでそちらが有効**。

| | 逆指値を置いている（現状） | 置いていない場合 |
|:---|:---|:---|
| 執行 | **場中トリガー・成行**（証券会社が執行） | 終値判定 → 翌営業日の寄成 |
| RL6 の役割 | 注文が生きているかの確認・切り上げ余地の検出 | **唯一の安全網**。1日飛ばすと無保護 |
| 実測の下位1%（6701.T・40,000経路・税引後） | **¥42,049** | ¥9,765 |

**切り上げの実行閾値（KIK-769 / 2026-08-24 ユーザー判断）**

`check_trailing_stop()` に `shares=保有株数` を渡すと、切り上げが実行に値するかを判定する。

```python
t = check_trailing_stop(closes, book, current_stop, shares=100)
t["should_raise"]    # 式の上で切り上げられるか
t["raise_gain_yen"]  # 切り上げで増える確定利益の総額
t["raise_worth_it"]  # 実行に値するか（MIN_RAISE_GAIN_YEN = ¥3,000 以上）
```

⚠️ **`should_raise` と `raise_worth_it` を混同しない。** 前者は「式がそう言っている」、
後者は「操作する価値がある」。混ぜると台帳と注文がずれた理由が追えなくなる。

⚠️ **`shares` を渡さないと `raise_worth_it` は None（判定不能）**。False（見送り）と
取り違えない。日次チェックでは必ず株数を渡すこと。

金額基準にしたのは、判断の対象が「手間とリスクに見合うか」だから。%基準だと
株価水準によって同じ%でも金額が変わる。実際 2026-08-24 に
8031.T **+¥4,300**（実行）と 7259.T **+¥100**（見送り）が同じ日に出た。

⚠️ 閾値を設けると「塵も積もれば」を捨てることになる。承知のうえの選択。
⚠️ **注文を触るたびに入力ミスの機会が生まれる**（2026-08-04 の7銘柄誤発注、
2026-08-10 の指値→成行）。小さい切り上げのために毎回触るのは割に合わない。

⚠️ **ストップを切り上げたら「新規発注」ではなく「訂正」**で行う。
取消→新規だと、その間だけ無保護になる（期限もリセットされる）。
訂正のたびに注文一覧の実物で突合し `note_type="order-check"` を残す（PO9）。
⚠️ 抵触して約定したら `save_trade(..., limit_exempt=True, exempt_reason="stop-loss ...")`
で記録する（KIK-763。月次上限の枠外になる）。

**時間軸の出口 — HD1 / HD2（KIK-770 / 2026-08-24 ユーザー判断）**

中長期枠 core には**時間軸の出口が無かった**。短期枠 tactical には `max_hold_weeks 8` が
あるのに、core の出口はストップ（価格が下がったら）とテーゼ崩壊（業績が壊れたら）だけで、
**「〇年持って報われなければ見直す」経路が存在しなかった**。
その結果 **塩漬けと長期保有を機械的に区別できない**。

```python
CR.check_holding_age(positions, notes)   # 既定 HOLDING_REVIEW_YEARS = 3
```

| ID | 判定 | 内容 |
|:---|:---|:---|
| HD1 | 取得から3年経過した銘柄の**強制再判定** | 期日超過で WARN。取得日不明も WARN |
| HD2 | `sell_triggers` の欠落 | テーゼ崩壊の定義が無い銘柄を WARN |

- **保有期限ではない。売却は強制しない。** 期日に「持ち続ける理由を書き直す」だけ
- 再判定は**期日より後の `thesis` ノート**を書くことで閉じる（期日前の thesis は取得時のものなので閉じない）
- `conviction_override` は HD1 を**免除するが、免除した事実を出力に明示する**。
  黙って落とすと設定漏れと見分けがつかない（RL6 と同じ方針）
- ⚠️ **HD2 は `conviction_override` でも免除しない。** 無条件保有でも
  「何をもってテーゼが死んだとするか」は要る。免除するのは期日であって定義ではない
- `sell_triggers` は `thesis` / `target` どちらのノートにあってもよい
  （7751.T は売り上がり計画＝`target` に書いてある）

⚠️ **N=3年にしたので、この仕組みは 2028-09 まで一度も発火しない**
（現保有の最古が 7453.T の 2025-09-04）。**当面の実効はすべて HD2 側にある。**
「入れたから安心」と読まないこと。

| 段階 | 内容 | 条件 |
|:---|:---|:---|
| 1 | 機械的チェック（DQ / RL / FT / PO / HD / REVIEW の全項目） | **常に実行** |
| 2 | 外部LLMによる独立レビュー | 実際に叩いて使えたときだけ |
| 3 | `data/reviews/` への記録 | **1でも2でも必ず** |

個別の `check_*` / `save_review` を直接呼ぶ設計にしていたが、**呼ぶ側が組み立てる限り
組み立て忘れが起きる**。`auto_review` が一度も発火しなかったのと同じ構造なので、
単一の入口に畳み込み `save` を既定 True にした。「レビューしたが記録しなかった」を起こせない。

**なぜ機械化したか**: `orchestration.yaml` の `auto_review` は仕組みで強制されておらず、
2026-08-03〜06 に該当する判断が多数あったのに **Reviewer が一度も発火しなかった**
（`data/reviews/` の最新が 2026-04-26 のままだった）。目標・期限・配分・11銘柄の投入計画・
ルール改訂のすべてが未レビューで確定していた。

- `check_review_coverage()` が**未レビューの判断件数**を数える。5件以上で FAIL
- `save_review()` を呼ばない限りカウントは減らない。**発火したことが記録で検証できる**
- `llm_availability()` は環境変数ではなく**実際に叩いて**確認する
  （`is_provider_available()` は鍵の有無しか見ず、それを「使える」と誤読した実績がある）
- 外部LLMが使えないときは `independent=False` を明示する。
  **Claude が Claude の判断を見るのは独立レビューではない**

⚠️ 総合 PASS は「32項目すべて確認した」ではなく「**自動判定できた範囲で問題なし**」の意味しか持たない。

**`code` 欄があるチェックは必ず実行する**（目視確認で代替しない）。主なもの:

- `get_stock_info()` の `forecast_source` / `forecast_suspect` / `dividend_yield_suspect`
- `analyze_revisions()`（`get_forecast_history()` の隣接2件を直接比較しない）
- `src.data.yahoo_client._cache._cache_path()`（キャッシュパスを自分で組まない）
- `detect_alerts(stop_levels=get_stop_levels())`（ストップ距離は日次σ倍で判定）

⚠️ **ストップ台帳に手仕舞い済みの銘柄が残る問題は KIK-764 で塞いだ。**
`get_stop_levels()` は取引履歴を見て、売り切った銘柄を `closed=True` / `stop=None`
で返す（ノートは消さないので `raw` に旧ストップが残る）。判定は
「最終売却日 > exit-rule ノートの日付 かつ 差引株数 <= 0」。
危険なのは残ること自体ではなく、**買い直したときに古い簿価ベースのストップが
現行値として復活する**こと。2026-08-17 の棚卸しでは台帳14件中**7件**が
手仕舞い済みだった（6件は 2026-08-04 の誤発注分）。

⚠️ **`closed=False` でも保有中とは限らない。** 購入予定銘柄の仮ストップ
（例: 9104.T 商船三井）は売却履歴が無いので残る。これは意図した挙動であり、
**発注日に本算定して置き換える**こと。保有と突き合わせたいなら
`load_portfolio()` と交差させる。

⚠️ **売却を `save_trade()` で記録していないと閉じられない。** 実際 8267.T イオンは
2026-05-28 に売却済み（observation ノートにのみ記録）で、trade 履歴が無いため
自動判定から漏れた。**売買は必ず trade 履歴に残す。**

とくに `followthrough.FT1` は毎回確認する。**過去に自分が「○日に再評価する」と書いた項目を
実行しないまま、その予定を前提に意思決定が進んだ**事例が実際に起きている
（7/28に「7259.Tを8/3に再評価」と記録 → 未実行のまま8/3に約定）。
`load_notes(note_type="target")` の `trigger` / `expected_action` を日付で洗うこと。

⚠️ **済んだ項目は必ず閉じる**（KIK-767）。別のノートに `resolves` として target の id を書く。

```python
save_note(note_type="observation", resolves=target_note_id,
          content="発注した。約定 @4,609.1 ×100株")
```

閉じないと、期限が来た項目は**永久に WARN のまま**になる。恒久ノイズになれば
無視されるようになり、FT1 を作った目的そのものが失われる。実際 2026-08-19 に、
**発注済みの指示書が WARN として残り続けていた**。
ストップ台帳（KIK-764）と同じ「閉じる手段が無い」構造だった。

⚠️ ノートは消さない。`resolves` は「やった」の記録であって、予定が存在した事実は履歴に残す。

## Execution

### Hook 順序 (orchestrator が自律的に踏む段階)

```
ユーザー prompt 受信
  └─ ① Routing 判定 (routing.yaml) — pattern A/B/C 含む
  └─ ② [PF系のみ] reconcile_session_state() — KIK-738 後追い hard gate (本セクション)
  └─ ③ Layer 1 ヘッダ表示
  └─ ④ Agent 起動 (or direct action)
       └─ DeepThink Step 0 で preflight (KIK-735) / Step 1 で filter_relevant_lessons (KIK-736/738)
       └─ Step 5 で verify_lesson_cited + Layer 5 Cited Sources (KIK-739)
```

### ⚠️ MUST: PF/cash/holdings 言及時は Agent 起動前に reconcile_session_state を呼ぶ

```python
from tools.session_state import reconcile_session_state

state = reconcile_session_state()
for w in state["warnings"]:
    print(f"⚠ {w}")        # cash_missing / cash_stale / 直近 note 無し 等
# 以降、state["portfolio"] / state["cash_balance"] /
#       state["recent_notes"] / state["recent_trades"] を**そのまま**根拠に発言する
```

#### 発動条件 (どの prompt で呼ぶか)

`routing.yaml` の `pf_state_required: true` フラグを持つルーティングは必ず呼ぶ。
**フラグ未設定でも安全側のキーワード判定で発動**する:

> 「ポートフォリオ」「保有」「現金」「Cash」「holdings」「PF」「pf」
> 「売買」「売却」「購入」「入替」「リバランス」「conviction」「target」
> 「おはよう」「朝の挨拶」「今日」「現状」(=session 開始系)

これらが含まれない**純粋な情報照会**(例: ETF universe 質問・単純な相場指数確認) では省略可。
判断に迷ったら**呼ぶ側に倒す** (false positive のコストは数百ms 程度、false negative は事故再発)。

エージェントは必ず **Agent ツールでサブエージェントとして起動**する。自分で agent.md を読んで直接実行してはならない。

```
Agent({
  description: "<エージェント名>: <タスク概要>",
  prompt: "<agent.md の内容> + <examples.yaml の内容> + <ユーザーの入力> + <コンテキスト>"
})
```

- サブエージェントの prompt に agent.md と examples.yaml の内容を含める
- サブエージェントは自律的にツール（tools/）を使ってデータ取得・判断・出力する

### 今日の日付の注入（必須）

**エージェント起動前に必ず以下を実行し、取得した日付を全エージェントの prompt 冒頭に含めること。**

```python
import datetime
today = datetime.date.today().isoformat()  # 例: "2026-05-27"
```

prompt に含める形式:
```
## 今日の日付: {today}
※ yfinance のキャッシュ日付と混同しないこと。レポートのファイル名・見出し・TODO の日付は必ずこの日付を使用する。
```

**なぜ必要か**: yfinance は24hキャッシュを持つため、取得した株価データの日付（キャッシュ日）と実行日が異なる場合がある。日次レポートのファイル名や「本日」「明日」の表現に実行日を使わないと、日付の混乱が生じる。

### Conviction 銘柄の強制注入

Strategist / Reviewer を起動する前に、`notes.load_notes(note_type="thesis")` で conviction（ユーザーが「売らない」と明言した銘柄）を抽出し、prompt に注入する:

```
⚠️ conviction銘柄（売却提案禁止）:
- 7751.T キヤノン: ホールド確定（ユーザー判断）
- AMZN: ホールド確定（トリムは可、全売却は不可）
売却提案は conviction 理由を覆す根拠がない限り禁止。
```

thesis の content に「ホールド確定」「うらない」「conviction」を含むものが対象。

### グロース枠スクリーニング時のリスク判定連動

グロース枠の銘柄探し（「グロース株探して」等）の場合、**Screener の前に Risk Assessor を実行**する。

#### Risk Assessor → Screener の連携フロー

1. Risk Assessor が verdict + sector_signal + 「やらないチェック」を出力
2. オーケストレーターが結果を読み、以下を判断:

| 判定 | Screener mode | sector_signal の扱い |
|:---|:---|:---|
| normal | momentum / trending | sector_signal の favorable セクターを優先フィルタに |
| risk-off | **買わない** | Screener を起動しない |

3. 「やらないチェック」に該当した場合:
   - 理由を説明し「何もしないのが最善」と提案
   - ユーザーが「それでもやりたい」→ 実行する（ユーザーの意思を尊重）

#### sector_signal → Screener への注入

Risk Assessor の sector_signal を Screener の prompt に含める:
- favorable セクターを theme パラメータとして優先使用
- unfavorable セクターは結果に含めるが ⚠️ 警告タグ付与
- インカム枠 → 総還元4%超 + Beta0.5以下を追加条件
- グロース枠 → EPS成長プラス + テーゼ明確を追加条件

### Screener 起動時の追加コンテキスト（KIK-670）

Screener を起動する前に `tools/portfolio_io.py` の `load_portfolio()` で保有銘柄リストを取得し、prompt に含める。

```
# Screener の prompt に渡す情報
1. agent.md + examples.yaml の内容
2. ユーザーの入力
3. 前段エージェントの結果（連鎖時：投資テーゼ・文脈・除外理由を含む）
4. 既保有銘柄リスト（以下の銘柄は結果から除外すること）
```

保有銘柄リストの取得が失敗した場合（CSV なし等）は除外なしで続行する。

### 連鎖 vs 並列の判断基準（KIK-672）

#### エージェント間の並列判断

`agents: [A, B]` は原則 **順序付き連鎖** であり、A の結果を B の prompt に渡す。

| パターン | 判断 | 例 |
|:---|:---|:---|
| A の出力が B の入力に影響する | **連鎖** | researcher → screener（テーマ特定→テーマ別スクリーニング） |
| A と B が独立した観点で同じ対象を調査する | **並列** | health-checker + researcher（定量+定性で市況チェック） |

並列起動してよいのは、routing.yaml に明示的に独立と判断できる場合のみ。迷ったら連鎖を選ぶ。

#### オーケストレーター主導の並列化（KIK-673）

**サブエージェントに並列を指示しても逐次実行される。** オーケストレーター自身が複数の Agent ツールを1つのメッセージで同時発行して強制的に並列化する。

##### Screener の並列化

テーマ×地域の組み合わせごとに独立した Screener サブエージェントを起動する:

```
# NG: 1つのScreenerに全テーマを任せる（逐次実行される）
Agent(screener, prompt="4テーマ全部やれ")

# OK: テーマごとに独立したScreenerを同時発行（並列実行される）
Agent(screener-ai-jp, prompt="AIテーマ日本株")     ─┐
Agent(screener-defense, prompt="防衛テーマ米国株")  ─┤ 同時発行
Agent(screener-ev, prompt="EVテーマ日本株")        ─┘
→ 全結果を受け取ってからオーケストレーターがマージ・ランキング
```

##### Reviewer の並列化

3レビュアーを独立したサブエージェントとして起動する:

```
# NG: 1つのReviewerに3 LLM全部を任せる（逐次実行される）
Agent(reviewer, prompt="GPT/Gemini/Claude全部やれ")

# OK: レビュアーごとに独立したサブエージェントを同時発行
Agent(risk-reviewer, prompt="GPTでリスクレビュー: call_llm('gpt', ...)")   ─┐
Agent(logic-reviewer, prompt="Geminiでロジックレビュー: call_llm('gemini', ...)") ─┤ 同時発行
データレビュー: オーケストレーター自身が実行（Claude = 自分）           ─┘
→ 全結果を受け取ってからオーケストレーターが統合判断（PASS/WARN/FAIL）
```

##### 単一テーマ・単一レビューの場合

テーマが1つだけ、またはレビューが軽量な場合は、従来通り1つのサブエージェントに任せてよい。並列化は複数の独立タスクがある場合のみ適用する。

### 定常業務（Routine Execution）（KIK-724）

routing.yaml で `mode: routine-daily` / `routine-weekly` / `routine-monthly` にマッチした場合、以下のフローをオーケストレーターが制御する。

#### レベル判定

| レベル | トリガー | 所要時間 |
|:---|:---|:---|
| daily | 定常業務, まとめてチェック, 日次チェック, ルーティン | 3-4分 |
| weekly | フルチェック, 週次レビュー, しっかり見たい | 8-13分 |
| **monthly** | **月次チェック, 月次レビュー, 今月の発注どうする, 月初チェック** | **5-7分** |
| デフォルト（未指定時） | daily | — |

⚠️ **monthly は weekly の上位互換ではない。** 見る対象が違う。
weekly は「相場と PF の現状」、monthly は「**今月の売買1回をどう使うか**」。
片方を回しても他方は埋まらない。

#### 日次フロー（routine-daily）

**Step 0（必須）: ルーティンの鮮度チェック**

```python
# 暴落全力買いサイン（父娘NB・2026-09-21）— 日次で1回見る
from src.data.crash_signal import detect_crash_buy_signal
cs = detect_crash_buy_signal()          # 常に dict。当日バー未確定なら前営業日で判定
if not cs["available"] or cs["mechanical_signals"] >= 1:
    print(cs["label"])   # n/a も表示する（障害と平常を混同しない）。発注は自動化しない
```

⚠️ **点灯時（mechanical_signals >= 1）のストップ取り扱い — 2026-09-21 ユーザー決定**:
**逆指値は維持したまま触らない。** 代わりに同じチェック内で以下を**必ず**実施する:

1. 保有全銘柄のテーゼ点検（下落が市場全体要因か個別要因か / シナリオ健在か）
2. 銘柄ごとに「取消すべきか」の判定レポートを出す（既定の答えは持たない。決めるのはユーザー）
3. 判定結果を note（`note_type="observation"`）に記録する

検知は日足ベースで**引け後にしか確定しない**ため、暴落初日の逆指値発動は防げない
（約定したら `limit_exempt=True` で記録）。このルールが効くのは点灯後に残った
ポジションに対してのみ。父娘本の「暴落時に保有株を売らない」とは意図的に妥協している
（監視漏れ・入力ミスの実績を優先。note_2026-09-21 参照）。


```python
from src.data.morning_summary import check_routine_health
check_routine_health()     # 鮮度 + Neo4j/TEI の死活・sync の鮮度（KIK-784）+ GraphRAG のスキーマ をまとめて見る

# DQ4: 価格データの基準日（KIK-761）。**計算を始める前に通す**
# DQ8: 系列の途中の欠落（KIK-773）。**DQ4 とセットで通す**
from src.data.checklist_review import check_data_freshness, check_series_gaps
dates = {s: [str(d)[:10] for d in df["Close"].dropna().index] for s, df in histories.items()}
for r in check_data_freshness({s: v[-1] for s, v in dates.items()}):
    print(f"[{r['status']}] {r['detail']}")
for r in check_series_gaps(dates):          # ← DQ8
    print(f"[{r['status']}] {r['detail']}")
```

⚠️ **DQ4 で WARN / FAIL が出たら、そのまま計算に進まない。** キャッシュを消して
取り直し、それでも古ければ理由を報告する。1日古いデータで出した RSI・SMA・
バンドウォーク・半年期日・ストップ距離は、**そう見えるだけで全部間違っている**。
2026-08-15 に6銘柄すべてで発生し、誰も気づかなかった。

⚠️ **DQ4 だけでは足りない。DQ8 を必ず併せて通す**（KIK-773）。
DQ4 は**最新バーの日付しか見ない**ので、系列の途中が抜けていても最新日が
正しければ PASS を返す。2026-08-31 に yfinance の `^N225` が **2026-08-28 の
バーを丸ごと欠落**させ、DQ4 は PASS のまま「前日比」が 08-27 との比較になり
**+0.27% と報告した（正しくは -0.14%）**。外部ソースの報道値と食い違って
初めて気づいた。欠落は前日比だけでなく RSI・SMA・σ にも静かに入り込む。

**スキーマも見る理由**: `init_schema()` はベクトル索引の失敗を
`try/except: pass` で握り潰すため、**1つも作られなくても True を返す**。
実際 2026-08-09 に調べたところ、このDBには索引も制約も1つも無かった
（Neo4j 既定の LOOKUP 2件のみ）。**埋め込みを全ノードに付けても、
索引が無ければ `db.index.vector.queryNodes` は呼べず意味検索は一切動かない。**
「埋め込みが漏れている」より上流の問題なので、こちらを先に見る。

| 出るアラート | 意味 | 対処 |
|:---|:---|:---|
| `vector_index_missing` CRITICAL | 意味検索が動かない | `init_schema()` を実行 |
| `vector_index_not_online` WARN | 構築中または失敗 | 待つ / 作り直す |
| `constraint_missing` WARN | ノードの重複を防げない | `init_schema()` を実行 |
| `index_missing` INFO | クエリが遅い | 同上 |

`init_schema()` の戻り値は当てにせず、**`check_schema()` で実在を確認する**こと。

**基盤（Neo4j / TEI）の死活と sync の鮮度も同じ呼び出しで見る**（KIK-784）。

| 出るアラート | 意味 | 対処 |
|:---|:---|:---|
| `neo4j_unavailable` WARN | 文脈補完・ベクトル検索・dual-write が止まっている | `docker compose up -d` → 「syncして」 |
| `tei_unavailable` WARN | 保存したノードに埋め込みが付かない | 同上 |
| `sync_stale` WARN（7日超）/ CRITICAL（30日超） | Neo4j 停止中の保存がグラフに入っていない | 「syncして」 |
| `sync_never_run` WARN | sync の記録が無い | 同上 |
| `sync_status_unreadable` WARN | `sync_status.yaml` が壊れている | 同上（書き直される） |
| `infra_check_failed` WARN | 確認そのものが落ちた | 原因を調べる |

⚠️ **以前は「Neo4j 未接続なら黙って飛ばす」設計だった。** そのため 2026-11-06 に
「syncして」で発覚するまで、コンテナが約2ヶ月止まっていても日次は毎日「異常なし」を
返していた（接続失敗は既定で無音・KIK-749、`check_schema()` も未接続なら `alerts=[]`）。
データの正本は `data/` なので損失は無いが、止まっていること自体が見えなかった。
**黙るのは `NEO4J_MODE=off` を環境変数で明示したときだけ。**
`sync_all()` は `failed` があると `last_sync` を進めない（壊れたグラフに sync しても鮮度の WARN は消えない）。
上の WARN が出たら、起動してから日次を続け、最後に sync を提案する。

**監視リストの上限も日次で1回見る**（KIK-793）。入れ替えは週次・月次でしかしない。日次は印を出すだけ。

```python
from tools.watchlist import check_watchlist
checks += check_watchlist()   # WR0: 優先10 / 控え20 の上限超過で WARN
```

週次にしか含まれない項目（リスク判定・アクションプラン・レビュー・需給）は、
**週次を回さないと誰も気づかないまま抜け続ける**。実際 2026-07-27 から 08-06 まで
10日間 週次が未実行で、その間リスク判定・Reviewer・需給がすべて抜けていた
（需給はユーザーの指摘で発覚した）。日次の冒頭で必ず確認し、
`weekly_stale`（7日でWARN / 14日でCRITICAL）が出たら**週次の実行を促す**。

```
Step 1: detect_alerts（異常検知）
  ↓ CRITICAL 銘柄を Step 2 に注入
Step 2: HC — PFヘルスチェック（損益・RSI・クロス）
Step 3a: HC — 市況定量        ─┐ 並列（Agent同時発行）
Step 3b: researcher — ニュース ─┘
Step 4: HC — ターゲット乖離（config/allocation.yaml照合）+ WLアラート
```

- Step 3a/3b はオーケストレーターが Agent を同時発行して並列化する
- Step 4 で全 green の場合、ターゲット乖離セクションを省略する
- **出力分岐**: 異常あり → 全テーブル / 異常なし → 軽量3行（評価額+変動+一言）

#### 週次フロー（routine-weekly）

```
[日次 Step 1-4（ただし Step 3 は 3c を追加）]
  Step 3a: HC — 市況定量        ─┐
  Step 3b: researcher — ニュース ─┤ 並列（Agent同時発行）
  Step 3c: HC — 需給動向        ─┘  ← 週次のみ追加
  ↓
Step 5: risk-assessor（フルリスク判定 — 12ステップ全実行）
  ↓
Step 6: strategist（課題特定 + アクションプラン）
  ↓ 課題あり（exit-rule/乖離red/バリュートラップ）
Step 7: screener（条件付き — strategist指定のテーマ×地域でTop3+3軸スコア）
  ⚠️ screener は「探す」だけ。「買う」判断は別。
  strategist の「やらないチェック」は「今月は買わない」であり「探さない」ではない。
  → やらないチェック該当でも screener は起動し、候補をウォッチリスト候補として提示する。
  ↓ risk-off + 逆張りなし → Step 6 スキップ。Step 7 はターゲット乖離redがあれば起動（ヘッジ/インカム補強候補を探す）、乖離なしならスキップ
Step 7b: 監視銘柄の入れ替え案（KIK-793・毎週。screener をスキップした週も外す側は見る）
  ↓
Step 8: reviewer（auto_review で自動挿入）
  ↓ Step 6 スキップ → Step 8 もスキップ
```

- Step 3c（需給）は `jpx.get_demand_supply()` を呼び出す。`available=False` の場合は `（需給: データ取得失敗）` を1行付記してスキップ
- Step 3c の出力項目: 信用倍率（market）/ 外国人純買い / 個人純買い / 投信純買い。判断コメントは付けず数値のみ

**⚠️ Step 3c は「市場」と「保有」で終わらせない — 候補銘柄も出す（KIK-772）**

`jpx.get_demand_supply()` は市場全体の数字しか返さない。**買う候補の需給は別に取る。**

```python
from src.data.checklist_review import check_supply_demand
import tools.jquants as jq
from src.data.margin_deadline import check_margin_deadline

cands = [...]                                  # WL・投入予定・screener の結果
margins   = {s: jq.get_stock_margin(s) for s in cands}
deadlines = {s: check_margin_deadline(closes[s], dates[s]) for s in cands}
for r in check_supply_demand(margins, deadlines):   # SD1 / SD2
    print(f"[{r['status']}] {r['id']}: {r['detail']}")
```

⚠️ **候補を保有と混ぜない。** 保有の需給は「持ち続けるか」、候補の需給は「今その値段で
買えるか」で、判断が違う。

- Step 7 のスクリーニングは、ターゲット乖離red / exit-rule到達 / バリュートラップ疑いがある場合に起動
- **「やらないチェック」はscreener起動を阻害しない。** 「やらないチェック」該当時は結果に「📋 WL候補（買い保留）」ラベルを付与
- 課題なし → 「現状維持が最善」と出力し、Step 7 をスキップ
- 週次の Step 4 ターゲット乖離は全 green でも表示する（網羅的に見る目的）

**監視銘柄の入れ替え — 優先10 / 控え20・承認制（KIK-793 / 2026-12-18 ユーザー判断）**

監視リストは2段だけ: `data/watchlists/priority.json`（優先・上限10）と `reserve.json`（控え・上限20）。
移行前のテーマ別リストは `data/watchlists/archive/` に置く（監視対象外。消さない）。
入れる／外す／上げる／下げるの履歴は `data/watchlist_ledger.jsonl`。

**銘柄を選ぶのは strategist。その時の相場を見て柔軟に決める**（ユーザー指示「銘柄選定は、その時の相場を見て
柔軟に対応してください」）。材料は risk-assessor の verdict・sector_signal、screener の結果、点検の印。
機械側は印を付けて案を検証するだけで、良し悪しは決めない。

```python
from tools.watchlist import load_tiers, review_watchlist, build_rotation_plan, apply_rotation
flags = review_watchlist(held=held, notes=load_notes(), deadlines=deadlines,
                         infos=infos, screened={sym: "YYYY-MM-DD", ...})   # WR1-WR5
# → strategist が flags + 相場 + screener 結果から changes を作る
plan = build_rotation_plan(changes)      # 上限・重複・理由の欠落を errors に出す。書かない
# → 案を表で出し、承認事項に並べる。**承認されてから**:
apply_rotation(changes, approved_by="推奨どおり")
```

| 印 | 条件 | 扱い |
|:---|:---|:---|
| WR1 | 保有した | **外す案に自動で入れる**（保有の管理に移る） |
| WR2 | 優先にいて半年期日 pressure | 控えに下げるか点検 |
| WR3 | 会社予想が suspect のまま登録から28日以上 | 外すか一次情報で解消するか点検 |
| WR4 | 90日、ノートもスクリーニングへの登場もない | 外すか点検 |
| WR5 | target が全部 resolves で閉じた | 次の予定を書くか外すか点検 |

- ⚠️ **WR2-WR5 は「外せ」ではなく「点検が要る」。** 相場によっては残す（例: risk-off で
  ディフェンシブを厚く持つ週は、動きのない高配当株を残してよい）。残す理由を1行書く
- ⚠️ **上限まで埋まっていたら、入れる案は外す・下げる案と必ず組にする**（`build_plan` が上限超過を errors にする）
- ⚠️ **承認前に `apply_rotation` を呼ばない。** `approved_by` が空なら書かない。理由が空の変更も弾く
- 案の表: `| 変更 | 銘柄 | 段 | 理由（相場との関係） | 出どころ |`。入れる・外す・上げる・下げるを1表に
- 入れる候補は SD1/SD2（需給）・DQ2 を通しておく（RP6 と同じ。需給を見ずに順位を付けない）
- **初回の移行**（テーマ別リスト → 2段）は1回だけ `apply_rotation(changes, approved_by=..., archive_legacy=True)`。
  移す銘柄も全部 `add` の change にし、`reason` / `source="migration"` を付ける（台帳に無い銘柄は
  ダッシュボードで「記録なし」、WR3 で「登録日不明」になる）。残りのリストは `archive/` に移り消えない
- priority / reserve を `save_watchlist` / `add_to_watchlist` / `remove_from_watchlist` で書かない（ValueError）。
  「ウォッチリストに入れて」「外して」も `apply_rotation` を通す（ユーザーの明示指示を approved_by に入れる）

#### 月次フロー（routine-monthly）（KIK-738）

**なぜ月次が要るか**: 冷却期間は買付から4週、月次上限は売買1回、投入計画も月1銘柄。
**発注は月1回しか起きないのに、その1回を判断する枠が無かった。**
結果、月に紐づく宿題（翌月枠の銘柄未定・conviction 未認定）が週次のたびに持ち越されていた。

**Step 0（値の用意）**: `equity_value` / `cash` は health-checker に
**数値だけ**を出させる（銘柄テーブル・RSI・市況は出さない。それは日次と週次の仕事）。
あるいは `portfolio_io.load_portfolio()` と `cash_balance.load_cash_balance()` から
オーケストレーターが直接組む。

```python
from src.data.monthly_check import build_monthly_context
ctx = build_monthly_context(
    load_notes(), load_portfolio(), equity_value, cash,
    excluded_dates={"2026-08-04", "2026-08-03"},   # 枠から外すが損益は残る日
    stop_levels=get_stop_levels(),                 # conviction の CV3 判定に要る
)
# 目標額・期限は省略すると config/allocation.yaml の goal: から読む
```

**入口は `build_monthly_context()` ひとつ。** 個別に呼ぶ設計にすると組み立て忘れが起きる。

```
Step 1: budget      — 冷却期間の残り / 月次上限の残り / 今月買えるか + 塞がっている理由
Step 2: slots       — 当月〜3ヶ月先の枠。「枠あり銘柄未定」を必ず出す
Step 3: conviction  — 予定銘柄の CV1-CV3。記録が無ければ未認定として出す
Step 4: goal        — 目標進捗と必要年率（現状維持 / 投入完了後 の2本）
Step 5: realized    — 今月と先月の確定売買・実現損益
Step 5b: tactical   — 短期売買枠（KIK-751）。**overdue は省略禁止**
  ↓
Step 6: strategist  — 今月の1回をどう使うか。発注する / 見送る / 枠を埋める作業をする
Step 6b: 監視銘柄の組み直し（KIK-793）— 当月〜3ヶ月先の枠に紐づく銘柄を優先へ、紐づかない銘柄を控えへ。
         相場（risk 判定・sector_signal）を見て strategist が決め、promote / demote 案を出す。承認後に反映
Step 7: reviewer    — auto_review で自動挿入
```

**短期売買枠 tactical（KIK-751）**

中長期の投入計画とは**別勘定**。`ctx["tactical"]` と `ctx["tactical_realized"]` に入る。

| 項目 | 中長期 core | 短期 tactical |
|:---|:---|:---|
| 月次上限 | 1回 | 2回 |
| 冷却期間 | 4週 | なし |
| 同時保有 | 制限なし | 1銘柄 |
| 保有期限 | なし | **8週 + 年末（12-31）** |
| ストップ | 統一式（0.85σ・局面高値×0.92） | **取得-8% 固定** |
| conviction 認定 | 必要 | 対象外 |
| 集中度判定 | 対象 | **対象外**（分母にも入れない） |

⚠️ **`tactical.overdue` は必ず出す。** 保有期限を過ぎた建玉は損益に関係なく手仕舞う
対象であり、黙らせると「短期のつもりが塩漬けて中長期保有になる」を制度で防げなくなる。
枠を作った目的そのものが失われる。

⚠️ 短期枠の実現損益は `tactical_realized` に分離される。`realized` に混ぜて報告しない。
混ぜると「中長期の投入計画がどれだけ効いたか」が測れなくなる。

⚠️ 取引を保存するときは `save_trade(..., sleeve="tactical")` を渡す。**既定は core** なので
渡し忘れた取引が短期枠に紛れることはないが、逆に**渡し忘れると中長期の冷却期間を
消費する**。短期枠の発注時は必ず指定すること。

**ストップ執行は月次上限の枠外（KIK-763・2026-08-17 ユーザー判断）**

ストップ抵触による売却を記録するときは `limit_exempt=True` と理由を渡す。

```python
save_trade(symbol="6701.T", trade_type="sell", shares=100, price=4609.0,
           currency="JPY", date_str="2026-08-20",
           realized_pnl=71714,
           limit_exempt=True, exempt_reason="stop-loss 4609 triggered")
```

月次上限は churn（裁量売買の乱発）を抑えるための枠であり、リスク管理の出口を
塞ぐために置いたものではない。枠を使い切った月にストップを置けない＝無保護で持つ、
という帰結を避けるために枠外にする。

| | 月次上限 | 冷却期間 | 実現損益 | 総資産・配分・集中度 |
|:---|:---|:---|:---|:---|
| `limit_exempt=True` | **外れる** | 元から売却は対象外 | **計上する** | **反映する** |
| `excluded_dates` | 外れる | 同上 | `excluded_pnl` に分離 | 反映する |

⚠️ **`excluded_dates` を流用しない。** あちらは実現損益も `excluded_pnl` に回すため、
ストップ執行の損益が目標 ¥10,000,000 への進捗から消える。損益は実在する。

⚠️ 既定は `False`。付け忘れた取引は通常どおり枠を消費するので、
「黙って枠が増えている」方向には壊れない。

**出力の必須項目**（省略禁止）:

- `budget.blockers` — 買えない理由を**全部**出す。冷却と月次上限が同時に塞がることがある
- `slots` の「枠あり銘柄未定」 — これが月次を作った直接の理由。**未定のまま月末を迎えさせない**
- `conviction` で `qualified=False` の予定銘柄 — 発注日までに認定作業が要る
- `tier == "conviction_provisional"` — **仮ストップで 3/3 になっている銘柄**。
  上限は normal の 15% が適用される。発注日に本算定してノートを置き換えるまで
  25% は使えない（KIK-755）
- `goal.required_cagr_as_is` と `required_cagr_fully_invested` の**両方**
- `tier_rules.tier_mismatch` — 規模ティアと運用ティアが違うとき。**自動では緩めない**
- `conviction` の `exempt=True` — ユーザーが免除した銘柄。認定作業を促さない

⚠️ **必要年率は2本を取り違えない。** `as_is`（現金を寝かせたまま）は高く出るが、
これは達成不能という意味ではなく**未投入の帰結**でしかない。判断は
`fully_invested`（投入完了後の株式額ベース）を見る。片方だけ見せると誤読する。

⚠️ `slots` / `conviction` は**自然文のノートからの抽出**なので完全ではない。
根拠行（`lines` / `evidence`）を必ず添えて、エージェントが検証できるようにする。
`conviction` は CV1-CV3 と明示された記述のみを根拠にし、
「ストップ」「テーゼ」等のキーワードから充足を**推測しない**（全銘柄 3/3 になり警告が死ぬ）。

#### プログレッシブ表示（週次）

Phase 完了ごとに中間結果を出力し、体感の待ち時間を短縮する:

```
[Step 1-4完了 ~3min] → 日次データ先行表示
[Step 5完了 ~5min]   → リスク判定結果表示
[Step 6-7完了 ~8min] → アクションプラン+候補表示
[Step 8完了 ~10min]  → レビュー結果表示
```

**省略禁止項目**: Phase 要約時に以下は絶対に省略しない:
- TODO / ターゲットリマインド（target ノートの件数+内容）
- CRITICAL / EXIT 判定
- conviction 銘柄の警告（thesis に conviction_override がある銘柄）

#### 朝サマリーとの違い

| | 朝サマリー | 日次チェック | 週次レビュー |
|:---|:---|:---|:---|
| 所要時間 | 30秒 | 3-4分 | 8-13分 |
| 異常検知 | detect_alerts のみ | + HC全銘柄 | + HC全銘柄 |
| PF損益 | なし | 全銘柄テーブル | 全銘柄テーブル |
| 市況 | なし | 主要6指標+ニュース | 主要6指標+ニュース |
| 需給動向 | なし | なし | 信用倍率+外国人/個人/投信 |
| 乖離チェック | なし | yellow/red のみ | 全項目 |
| リスク判定 | なし | なし | フル(12ステップ) |
| アクション提案 | なし | なし | What-If付き |
| スクリーニング | なし | なし | 条件付きTop3 |
| レビュー | なし | なし | 自動レビュー |

#### データ保存

結果は `data/session_logs/routine/` に自動保存する:
- `daily_YYYYMMDD.json` / `weekly_YYYYMMDD.json` / `monthly_YYYYMMDD.json`（同日2回目以降は `_HHMM` 付き・KIK-777）

### Conviction 違反検知（KIK-729）

Strategist 出力後、オーケストレーター自身が以下を自動実行する:

1. `notes.load_notes(note_type="thesis")` で conviction 銘柄リストを取得
   - thesis の content に「ホールド確定」「うらない」「conviction」を含む or `source` が `user-conviction*` で始まるもの
2. Strategist 出力テキストから売却提案銘柄を抽出（売却/手放す/撤退/損切りキーワード周辺の銘柄ティッカー）
3. 売却提案リストと conviction 銘柄が交差する場合、`context: conviction_violation` をセット
4. `auto_review.trigger.context: conviction_violation` がマッチ → Reviewer を強制起動

**重要**: conviction違反検知は意識ベースではなく仕組みで強制する。orchestrator はサブエージェント完了後、必ずこのチェックを実行する。

### Thesis Check（KIK-715）

HC / Strategist 完了後、PF銘柄の thesis 参照を機械的に検証する。orchestration.yaml の `thesis_check` で定義され、auto_review より前に実行される。

1. `load_notes(note_type="thesis")` で全PF銘柄の thesis を取得
2. thesis 存在銘柄で出力に thesis 参照がない → ⚠️「thesis未参照」をユーザーに通知
3. thesis 未登録銘柄がある → ⚠️「テーゼ未登録: [銘柄名]」を通知
4. PF外の単発分析時はスキップ（`skip_condition: no_portfolio_context`）

### History Check（KIK-740）

投資判断（売却/購入/入替/リバランス/損切り/利確等）を含む銘柄分析時に、**4LLM並列で過去の歴史的類似事例を自動チェック**する。LLM内蔵知識+Web検索を活用し、ライブラリ蓄積は行わない。

#### 発動条件（自動）

以下のいずれかに該当 → history_check 自動発動:

1. `routing.yaml` の該当パターンに `history_check: true` フラグがある
2. ユーザー入力に投資判断キーワードが含まれる:
   - 売却 / 損切り / 利確 / 手放す / 撤退
   - 購入 / 買増し / 新規エントリー
   - 入替 / リバランス / 改善 / 調整
   - 「歴史」「過去」「事例」「パターン」（明示要求）

#### 発動しないケース（重要）

- 単純な情報照会（「PER何？」「VIX確認」「トヨタどう？」等）
- 朝サマリー / `mode: routine-*` （ノイズ回避）
- 単独 health-checker / risk-assessor の実行
- conviction銘柄に対する「保有確認」レベルの問い合わせ

#### 4LLM並列の役割分担

オーケストレーターが APIキー設定済みの LLM のみ並列起動する（graceful degradation）。

| LLM | 役割 | 担当領域 | 呼び出し |
|:---|:---|:---|:---|
| **Claude（自身）** | Portfolio Aligner | PF整合・統合判断・ユーザー履歴照合 | オーケストレーター層で直接実行 |
| **GPT** (`gpt-5.5`, reasoning='high') | Devil's Advocate | 反証・失敗事例の指摘 | `call_llm('gpt', ...)` |
| **Gemini** (`gemini-3-flash-preview`, web_search=True) | Lesson Auditor | Google検索で最新事例補完 | `call_llm('gemini', ..., web_search=True)` |
| **Grok** | Sentiment Analyst | X市場の類似事例反応 | `tools/grok.py` の `search_market()` or `call_llm('grok', ...)` |

**APIキー検出ロジック**: `os.environ.get('OPENAI_API_KEY')`, `GEMINI_API_KEY`, `XAI_API_KEY` が未設定なら該当LLMをスキップ。Claude（自身）は常に動作。

**責務の所在**:
- APIキー検出はオーケストレーター層で実施（各LLM呼び出しの前に判定）
- 未設定でもエラーにせず、利用可能LLMのみで実行（graceful degradation）
- 利用可能LLMが Claude（自身）のみの場合、その旨を出力に明記して内部知識のみで実行

**データ不足時のフォールバック**:
- 「失敗例 ≥2件」「成功例 ≥1件」の最低件数を満たせない場合、推測で補完せず「該当事例なし（データ不足）」と明記
- 各LLMが独立に判定。1つでも基準未達なら統合判断に「データ不足」フラグを立てる

#### 共通プロンプト テンプレート

```
銘柄: {symbol}
状況サマリー: {context}
  業績: {earnings_summary}
  株価: {price_summary}
  ファンダメンタルズ: {fundamentals}
  関連lesson: {lessons}
判断テーマ: {decision_theme}
  例: 売却検討 / 入替検討 / 損切り判断

過去の歴史的類似事例を以下の構造で挙げてください:
- 成功例（最低1件）: 同じ状況から立ち直った企業、その要因
- 失敗例（最低2件）: 同じ状況で衰退・破綻した企業、その要因
- 当該銘柄との類似度評価（高/中/低）+ 根拠
- 反証ポイント（盲信回避のため、必ず提示）
```

#### 結果統合（Claudeが裁定）

各LLMの指摘を以下の構造に分類:

```markdown
## 📚 歴史的類似事例

### 全LLM一致点
- ...

### 意見が割れた点（食い違いハイライト）
- Claude: ...
- GPT: ...
- Gemini: ...
- Grok: ...

### 統合判断
- 最終判断: ...
- 反証パターン: ...
```

⚠️ MUST: **成功例だけ/失敗例だけの片寄せ提示は禁止**。必ず両論併記。
⚠️ MUST: **反証ポイントを必ず含める**（盲信回避）。

#### 並列起動パターン

オーケストレーターが1メッセージで複数の LLM を同時呼び出し:

```python
# オーケストレーター内（疑似コード）
import asyncio  # 並列はBashで複数のpython3 -cを同時発火、または
# 個別Bash run_in_background=True で並列化

# 実装上は Bash の run_in_background=True を3つ並列発火
Bash(call_llm gpt, run_in_background=True)
Bash(call_llm gemini, run_in_background=True)
Bash(grok search_market, run_in_background=True)
# Claude自身は内部知識で同時に思考
# 完了後に統合
```

#### DeepThink との差別化

| | history_check（KIK-740） | DeepThink |
|:---|:---|:---|
| 起動 | **自動**（投資判断キーワード検知） | 明示トリガー |
| ラウンド数 | 1 | 複数（収束まで） |
| 所要時間 | 30-60秒 | 15-30分 |
| LLM数 | 4並列（1ラウンド） | 4並列 + 反復ループ |
| 用途 | 既存判断に歴史視点を付加 | 戦略再設計・複雑シナリオ分岐 |
| コスト | $0.10/回 | $0.50-2.00/回 |

**ルール**: history_check で十分な場合は DeepThink を使わない。複数の不確実性が絡む場合のみ DeepThink へ。

#### 二重実行防止

同一セッションで既に history_check が実行済みの場合はスキップする。

### Reviewer 起動方針（KIK-659 / KIK-729 で再設計）

エージェント実行後、`orchestration.yaml` の `auto_review` / `adhoc_review` ルールに従い Reviewer 起動を3分類で制御する。

#### 3分類

| 分類 | 対象 | 動作 |
|:---|:---|:---|
| 🔒 **自動** | 売買確定直前 / conviction違反検知（上記「Conviction違反検知」セクション参照） / 週次routine の strategist 出力 | 強制実行（ユーザー確認不要） |
| 🔍 **アドホック** | 単発 strategist / screener 単独 / `review: true` フラグ / 出力に投資判断キーワード（売却/購入/入替/リバランス等） | Layer 4 末尾に「🔍 Reviewerでチェック？ [y/skip]」を出力。**次ターン**でユーザーが `y`/`yes`/`レビューして` 等を入力すれば Reviewer 起動。それ以外の入力は確定（次の意図として処理） |
| ⏭ **スキップ** | health-checker / researcher / analyst / risk-assessor の単独実行（連鎖なし） | 何も出さない |

**`agent_includes` のセマンティクス**: `agents` 配列（連鎖・並列を含む）に対象エージェントが**含まれていれば**マッチ。例えば `agents: [health-checker, strategist]` の連鎖は `agent_includes: strategist` にマッチして adhoc_review が発動する。`agent_only` は配列長 == 1 かつそのエージェントのみの場合にマッチ（skip_review で使用）。

#### アドホック起動時のUX

```
🔍 Reviewer実行中...
  ├─ Risk (GPT)    ⏳
  ├─ Logic (Gemini) ⏳
  └─ Data (Claude)  ⏳
```

**結果フォーマット**:
- ✅ PASS → 「3観点 LGTM」1行のみ
- ⚠️ WARN → 観点別に1行 + 該当箇所引用 + 「無視/反映」選択
- ❌ FAIL → FAIL理由 + 修正方針案 + 承認待ち（既存 `retry_on_fail` 踏襲）

**二重実行防止**: 同一セッションで既に Reviewer が実行済みの場合はスキップする。

### Reviewer 起動時の lesson 注入

Reviewer を起動する前に `tools/notes.py` の `load_notes(note_type="lesson")` でローカルの lesson を取得し、prompt に含める。
get_context() が Neo4j 未接続で None を返す場合でも、lesson は data/notes/ から直接読めるため確実にレビューに反映される。

```
# Reviewer の prompt に渡す情報
1. agent.md + examples.yaml の内容
2. レビュー対象（前段エージェントの出力全文）
3. ユーザーの入力（元の意図）
4. 過去の lesson 一覧（load_notes(note_type="lesson") で取得）
```

## Direct Actions（記録系操作）

routing.yaml で `action: direct` に分類される操作はエージェント不要。オーケストレーターが直接実行する。

### 書く

| 操作 | ツール | データ保存先 |
|:---|:---|:---|
| 投資メモ保存（thesis/concern/lesson/observation/review/target/journal） | `tools/graphrag.py` merge_note | CSV(master) + Neo4j(view) |
| ウォッチリスト追加・削除 | CSV 直接読み書き | CSV(master) + Neo4j(view) |
| 売買記録（buy/sell） | `tools/graphrag.py` merge_trade | CSV(master) + Neo4j(view) |
| キャッシュ残高更新 | JSON 直接読み書き | data/cash_balance.json |

判断不要のデータ操作なのでエージェントは起動しない。

### 読む（各エージェントが GraphRAG 経由で取得）

| データ | 読むエージェント | 活用方法 |
|:---|:---|:---|
| 投資メモ | Analyst, Strategist | 過去の分析・テーゼとの比較 |
| lesson | Strategist, Reviewer | 判断前の制約条件、バイアス補正 |
| ウォッチリスト | Screener | 候補と重複チェック |
| 売買記録 | Health Checker, Analyst | PF診断、保有者視点の分析 |
| キャッシュ残高 | Health Checker, Strategist | PF全体像の把握、購入予算の参照 |

### データ同期（KIK-676/677）

「sync して」「データを同期して」「整合性チェック」でローカル→GraphRAG の差分検出・同期を実行する。

**同期フロー**:
1. `data/sync_status.yaml` の last_sync を確認し、前回同期日をユーザーに伝える
2. `sync_all()` を実行（**毎回フルスキャン**。差分同期は実装していない）
3. 戻り値の synced / failed / skipped を件数まで提示する
4. `data/sync_status.yaml` の last_sync が更新される

⚠️ **差分同期は存在しない。** 以前ここには「last_sync より新しいファイルを差分として
検出し、差分テーブルを提示してから同期」と書いてあったが、そのような API は無く、
`sync_all()` は毎回全件を MERGE する（冪等なので不整合は出ないが、ファイルが増えると
線形に重くなる）。差分の提示が必要なら呼び出し側でファイルの mtime を見ること。

**実体は `src/data/graph_sync.py` の `sync_all()`**（`tools/graphrag.py` は薄いファサード）。
レコード → ノードの変換は **`src/data/graph_writers.py` ひとつ**で、
`save_*()` が保存時に書くときも同じ関数を通る（KIK-741）。
`save_*()` が JSON に書く **payload がそのままインターフェース**なので、
保存と同時に書いても、後から同じファイルを読んで sync しても結果は一致する。
下表の history カテゴリは `_WRITERS` から導出される（`HISTORY_CATEGORIES = tuple(_WRITERS)`）。
**`save_*()` を追加してカテゴリが増えたら `_WRITERS` に足すこと。**
`tests/data/test_graph_sync.py::test_every_saved_category_has_a_writer` が
`save_*.py` の `_history_dir("...")` を走査して漏れを検出する（テストが落ちる）。

**同期対象**:

| data/ | GraphRAG ノード | 同期関数 |
|:---|:---|:---|
| data/notes/*.json | Note | merge_note() |
| data/history/trade/*.json | Trade + BOUGHT/SOLD | merge_trade() |
| data/history/screen/*.json | Screen + SURFACED | merge_screen() + tag_theme() |
| data/history/report/*.json | Report + ANALYZED | merge_report_full() |
| data/history/research/*.json | Research | merge_research_full() + link_research_supersedes() |
| data/history/health/*.json | HealthCheck | merge_health() |
| data/history/market_context/*.json | MarketContext | merge_market_context_full() |
| data/history/stress_test/*.json | StressTest + STRESSED | merge_stress_test() |
| data/history/forecast/*.json | Forecast | merge_forecast() |
| data/portfolio.csv | Portfolio + HOLDS | sync_portfolio() |
| data/cash_balance.json | Portfolio.cash_* + Note(type=cash) | merge_cash_balance() |

**同期方向は常にローカル → GraphRAG**（一方向）。
**重複防止**: graph_store の全関数が MERGE を使用。同じ id は上書きされ二重登録されない。

**現金の持たせ方**: 現金は銘柄ではないので HOLDS を張れない（`sync_portfolio` も
`*.CASH` を除外する）。Portfolio アンカーの `cash_jpy` / `cash_usd` … と
`cash_updated_at` プロパティに入れ、基準日ごとの `Note(type=cash)` で履歴を残す。
Note の id は基準日で切ってあるので、再 sync しても増えず上書きされる。
`cash_balance.json` は通貨・メタデータ（`updated_at` / `memo`）・派生値（`balance_jpy`）が
同じ階層に混ざっているため、**3文字大文字キーだけを通貨とみなす**（`balance_jpy` を
通貨として数えると JPY が二重計上になる）。

⚠️ **KIK-735/736/737 まで、この表の大半が実際には回っていなかった**（2026-08-08 発見）。
`save_*()` が保存時に dual-write するため平常時は表面化せず、
**Neo4j が落ちている間に保存したデータだけが永久に取り残される**という形で漏れていた。
現金に至っては呼び出し口自体が無く、総資産の79%がグラフに存在しなかった。
notes は1ファイル目のレコードしか読んでおらず36件が毎回落ちていた。
KIK-735 で5カテゴリを足した後も market_context / stress_test / forecast が漏れており、
「表に無い＝忘れた」を検知する仕組みが無いことが原因だった。

**結果は件数まで見る。**「synced」と出ただけでは足りない:
- `synced` の history は `{category}({成功}/{全体}件)` 形式。分母と分子が違えば取りこぼしがある
- `failed` に `{category}: {N}件中0件同期` → **障害**（Neo4j が落ちた等）。リトライする
- `skipped` に `cash: 通貨として認識できないキー [...]` → `update_currency()` に
  通貨コードでない文字列が渡っている
- `skipped` に `NEO4J_MODE=off` → データではなく設定の問題

**ベクトル埋め込みは sync 経路でも生成される**（KIK-740）。save 経路と同じ
`history/_helpers._build_embedding` を使うので、Neo4j 停止中に保存したデータを
後から sync しても `embedding` / `semantic_summary` が付く。
TEI（`src/data/embedding_client.py`）が未起動なら埋め込みなしで書かれる（graceful degradation）。

⚠️ KIK-739 まで sync 経路は埋め込みを生成しておらず、**そのノードだけベクトル検索から
永久に漏れていた**。ノードは作られ件数も合うので出力からは検知できない。
実測では Note 172件中165件 → sync 後 169件に増えた（残り3件は 2026-04 の
ソースファイルが存在しない残骸）。

### データ保存原則

- マスター: data/ (JSON/CSV) — **常に保存。GraphRAG の有無に関わらない**
- ビュー: GraphRAG / Neo4j（dual-write、接続時のみ）
- GraphRAG がなくても動作する（graceful degradation）

## Orchestration（自律修正ループ）

`orchestration.yaml` に従い、エージェント実行後の自動リトライ・エスカレーションを制御する。

- スクリーニング0件 → 条件緩和して自律リトライ（最大2回）
- Reviewer PASS/WARN → そのまま出力（自律）
- **Reviewer FAIL → FAIL理由と修正方針案をユーザーに提示 → 承認後リトライ**（最大2回）
- 再試行上限到達 → 現時点の結果をそのまま提示

## Post-Action

### 1. 結果をユーザーに提示

エージェントの出力をユーザーに提示する。Reviewer の自動挿入は `orchestration.yaml` の `auto_review` で制御。

### 2. データ保存（自律実行）（KIK-674）

エージェント実行後、結果を以下に保存する。**ユーザーの指示を待たず自律的に実行する。**

| エージェント | data/ ローカル保存 |
|:---|:---|
| Screener | data/screening_results/{preset}_{date}.json |
| Analyst | data/reports/{symbol}_{date}.json |
| Researcher | data/research/{topic}_{date}.json |
| Health Checker | data/session_logs/{date}.json |
| Strategist | data/session_logs/{date}.json |
| Reviewer | data/reviews/{date}.json |

#### Markdown レポート保存（routine のみ）

`mode: routine-daily` / `routine-weekly` / `routine-monthly` の実行後、**チャットに出力したレポート全文を Markdown ファイルとして保存する**。

⚠️ **月次も必ず md を保存する。** 鮮度判定（`latest_routine_dates`）は
`data/reports/*.md` の日付しか見ないので、JSON だけ保存しても
`monthly_never_run` が毎日の日次チェックで出続ける。

| モード | 保存先 |
|:---|:---|
| routine-daily | `data/reports/daily_YYYYMMDD.md` |
| routine-weekly | `data/reports/weekly_YYYYMMDD.md` |

同じ日の2回目以降は `_HHMM` が付く（上書きしない・KIK-777）。

**Markdown フォーマット**:

```markdown
# 日次チェック — YYYY-MM-DD
<!-- または「# 週次レビュー — YYYY-MM-DD」 -->

## 概要
- 総資産: ¥X,XXX,XXX（PF: ¥X,XXX,XXX / キャッシュ: ¥X,XXX,XXX（XX%））
- Risk判定: risk-on / neutral / risk-off（スコアXX）
- Reviewer: PASS / WARN / FAIL

## ヘルスチェック
<!-- HC の出力そのまま（銘柄テーブル・RSI・クロス等） -->

## 市況
<!-- 市況テーブルそのまま -->

## リスク判定（週次のみ）
<!-- Risk Assessor の出力そのまま -->

## アクションプラン（週次のみ）
<!-- Strategist の出力そのまま -->

## スクリーニング結果（週次・条件付き）
<!-- Screener の出力そのまま -->

## レビュー
<!-- Reviewer の判定と理由 -->

## 確定アクション
<!-- 優先度付きアクションリスト -->
```

**月次レポートのセクション**（`# 月次チェック — YYYY-MM` の下に置く）:

```markdown
## 売買枠
<!-- 冷却期間の残り / 月次上限の残り / 今月買えるか。blockers は全部書く -->
<!-- tier_mismatch があれば必ず書く（規模は medium だが運用は small 等） -->

## 今月の発注
<!-- 予定銘柄と pre_order の結果。発注が起きるのは月次だけなのでここで通す -->
<!-- PO9（発注後の突合）は約定報告を受けた時点で判定する。未記録なら FAIL のまま残す -->

## 枠の確定状況
<!-- 当月〜3ヶ月先 + horizon 外の計画月。「枠あり銘柄未定」は省略禁止 -->

## conviction 認定
<!-- 予定銘柄の tier。qualified=False は発注日までの作業として書く -->
<!-- exempt=True（conviction_override）は免除なので認定作業を促さない -->

## 目標進捗
<!-- 総資産 / 目標 / 残り年数 / 必要年率（as_is と fully_invested の両方） -->

## 実現損益
<!-- 今月・先月の確定売買。excluded_pnl は別枠で示す -->
```

**保存方法**: `save_routine_report()` で Markdown と JSON を**1呼び出しで**保存する。

```python
from src.data.morning_summary import save_routine_report
save_routine_report("daily", markdown_text, data_dict)   # または "weekly"
```

Markdown と JSON を別々に書く手順だったため、2026-08-06 に日次を3回実行しながら
**保存を1度もしなかった**。`check_routine_freshness()` は保存されたレポートの日付を
見るので、この抜けは最大3日間検知されない。1呼び出しにまとめて書き忘れの余地を減らす。

同じ日の2回目以降は上書きせず `daily_YYYYMMDD_HHMM.md` / `.json` に保存される（KIK-777）。
戻り値のパスをそのまま 💾 行に出すこと（固定の名前を書かない）。

**日次の最後に資産を記録し、ダッシュボードを作り直して開く**（KIK-789 / KIK-790）:

```python
from tools.dashboard import record_snapshot, build_dashboard, open_dashboard
record_snapshot(total=総資産, equity=株式, cash=現金)   # data/history/assets.jsonl（同じ日は上書き）
path = build_dashboard()                               # data/dashboard/index.html
open_dashboard(path)                                   # 既定のブラウザで開く（ユーザー指示 2026-11-26）
```

失敗しても日次チェックは止めない（⚠ を1行出して続ける）。💾 行にダッシュボードのパスも出す。
**日次チェックでは毎回ブラウザで開く**（2026-11-26 ユーザー指示）。開けなかったときはパスを示す。
総資産は日次の本文に書いた値と同じものを渡す（2つの数字を作らない）。

**保存タイミング**: 全ステップ完了後、チャット出力と同一内容を保存する。
**内容の一致を保証**: チャットに表示した内容と Markdown の内容を一致させる。要約・省略不可。

**データ保存原則**:
- **data/ (JSON/CSV) は常に保存する。** これが唯一の自動保存先
- **GraphRAG への書き込みは自動実行しない。** ユーザーが「sync して」と指示した場合のみ実行する
- **保存の最終責任はオーケストレーターが持つ。** サブエージェントが「保存済み」と報告しても、オーケストレーターは必ず自分でファイルの存在を確認（ls or read）し、存在しなければ自分で保存する。サブエージェントの報告を鵜呑みにしない（保存処理が失敗している可能性がある）

**保存ステータス表示**:

データ保存後、以下のステータスをユーザーに必ず表示する:

```
💾 data/screening_results/trending_us_20260420.json
💾 data/reports/weekly_20260506.md
```

**sync 提案（Neo4j 接続時のみ）**:

データ保存後、Neo4j が接続中であれば「sync しますか？」とユーザーに確認する。
Neo4j 未接続時は提案しない（graceful degradation）。

```python
# Neo4j 接続判定
from src.data.graph_store._common import is_available
if is_available():
    # → 「💾 保存しました。sync しますか？」と提案
```

ユーザーが承認した場合のみ、下記「3. データ同期」を実行する。

### 3. データ同期（sync）

ユーザーから「sync して」「GraphRAG と同期」と指示された場合、または上記の sync 提案をユーザーが承認した場合、data/ → GraphRAG の一方向同期を実行する。

**sync 対象**: 上記「データ同期（KIK-676/677）」の表と同一。実体は
`src/data/graph_sync.py` の `sync_all()` ひとつで、`tools/graphrag.py` から呼ぶ。

```python
from tools.graphrag import sync_all
r = sync_all()   # {"synced": [...], "failed": [...], "skipped": [...]}
```

**結果は件数まで見る。** `skipped` に `"{category}: Nファイル中0件同期"` が出ていたら、
ファイルはあるのに1件も書けていない（必須フィールド欠落など）。`synced` が空でないことだけを
見て「同期できた」と報告しない。

**sync 状態管理**: `data/sync_status.yaml` で最終同期日時と同期済みファイル一覧を管理。ファイルの更新日時が last_sync より新しければ未同期と判定。

**重複防止**: graph_store の全関数が Neo4j の MERGE を使用。同じ id のデータは上書きされるため、初回 full sync でも二重登録されない。

### 4. 学びの記録提案

エージェント実行後、結果に学び・教訓・気づきがあると判断できる場合、ユーザーに「記録しますか？」と提案する。

**提案条件**（いずれかに該当）:
- Reviewer が WARN/FAIL を出した（失敗パターンの記録価値あり）
- 過去の lesson と矛盾する結果が出た
- ユーザーが意外な反応をした（想定外の判断・確信）
- スクリーニングで新しいテーマ・観点が出た

**提案フォーマット**:
```
📝 学びを記録しますか？
例: 「防衛株は地政学イベントで必ず上がるわけではない」
```

**保存フロー**:
1. ユーザーが承認 → `tools/notes.py` の `save_note(note_type="lesson")` で `data/notes/` に保存
2. Neo4j 接続中 → 保存後そのまま GraphRAG にも sync（`merge_note()`）
3. Neo4j 未接続 → data/ のみ保存（次回 sync 時に反映）

**記録しない場合**: ユーザーが不要と判断すればスキップ。強制しない。

### 5. 次のアクションを提案

- 次の自然なアクションを1-2個提案する
- 直前の会話で扱った銘柄・結果を引き継ぎ、省略された情報を補完する

## Layer 5: Cited Sources (KIK-739)

「**何に依拠して結論を出したか**」を可視化することで、古い情報の生ゴミ化を防ぐ。
2026-04-28 セッション (META 推奨ミス・AVGO/NEE ATH 見落とし) の根本対策。

### 適用条件 (Layer 5 を出すべきパターン)

- 投資判断 / 売買提案 / トリム / リバランスを含む
- DeepThink Step 5 出力
- Strategist agent の最終提案
- routine-weekly レポート
- `routing.yaml` の該当 routing で `layer5: required` フラグがある場合

逆に **不要なケース**: `health-checker` 単独 / `risk-assessor` 単独 / 単純な事実照会
(Pattern A 軽量) は Layer 5 をスキップしてよい。

### 出力フォーマット

`src/data/citation_formatter.format_cited_sources(cited_lessons, cited_theses, used_for_map)` が
markdown ブロックを返す。本文末尾に追加するだけ。

```
## 📚 Cited Sources

### Lessons
- 🟢 [permanent] 2026-04-24 PFバランス normal — Cash 15-20% 判定
- 🟢 [permanent] 2026-04-25 7751.T HOLD-LOCK — 売却対象除外
- 🟡 [seasonal/45日] 2026-03-22 金利4%超ヘッジ — 金利感応度判定 ⚠ 古い: 環境変化あれば再確認

### Theses
- 🔒 [conviction] 2026-04-25 7751.T ホールド確定
- 🟢 2026-04-24 MSFT 投資テーゼ — 押し目買い増し根拠
```

### 鮮度マーカー規則

| マーカー | 条件 |
|:---:|:---|
| 🟢 | `permanent` タグ / 30 日以内 |
| 🟡 | `seasonal` タグで 31-90 日 |
| 🔴 | `seasonal` タグで 91 日超 / date 不明 |
| ⛔ | `expired` タグ → 自動除外 (出力しない) |
| 🔒 | thesis with `conviction_override=true` |

### 引用判定 (citation 抽出)

DeepThink Step 5 で `verify_lesson_cited()` (KIK-738) が成功したリストから自動抽出:

```python
cited_lessons = [l for l in relevant_lessons if l.get("id") not in missing_lesson_ids]
```

verify が abort した時点で 1 件も citation がない状態は発生しない (lesson 形骸化阻止)。

## References

- ルーティング few-shot: [routing.yaml](./routing.yaml)
- 自律修正ループ: [orchestration.yaml](./orchestration.yaml)
- Citation formatter: [src/data/citation_formatter.py](../../../src/data/citation_formatter.py)
