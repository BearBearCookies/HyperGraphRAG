# CLAUDE.md

## 專案目標

以 Zotero 的 `心輔中心Project/Chatbot` collection 為研究語料來源，
在 remote SSH 環境完成以下流程：

1. 用 `pyzotero` 將可取得真實全文的論文同步到本地 corpus
2. 用 Graphify 對論文全文做知識圖譜與社群分析
3. 用 HyperGraphRAG 對同一批全文建立 n-ary hypergraph
4. 在報告中對比 Graphify（一般 graph）與 HyperGraphRAG（hypergraph）

## 環境設定

- 目前工作目錄：`/raid/cykuah/projects/HyperGraphRAG`
- SSH remote 環境使用 `127.0.0.1`，不要用 `localhost`
- Ollama endpoint：`http://127.0.0.1:11434`
- 主模型：`qwen3-coder:30b`（品質高但慢）/ `gemma3:4b`（快速測試用）
- Embedding 模型：`nomic-embed-text:latest`
- `AGENTS.md` 是 `CLAUDE.md` 的 symlink，更新這份文件會同步影響 Codex 專案說明
- Graphify 應在 remote Codex 環境使用，不要依賴 Desktop Codex 直接讀取這個 SSH workspace

## 專案結構

```text
HyperGraphRAG/
├── AGENTS.md                  # symlink -> CLAUDE.md
├── CLAUDE.md
├── .env                       # ZOTERO_API_KEY（不進 git）
├── .env.example               # key 名稱範本
├── .gitignore
├── config.py                  # Ollama / OpenAI env 設定，自動載入 .env
├── verify_ollama.py           # Ollama 連線驗證
├── sync_zotero_chatbot.py     # Zotero -> paper-source corpus 同步腳本
├── run_pipeline.py            # HyperGraphRAG 建圖入口（支援 --limit / --model / --gleaning）
├── paper-source/
│   ├── pdfs/                  # Zotero 附件下載後的 PDF
│   ├── docs/                  # Graphify-ready Markdown with YAML frontmatter
│   ├── fulltext_contexts.json # HyperGraphRAG.insert(...) 可直接讀取的字串清單
│   ├── manifest.json          # 成功同步的論文索引
│   └── missing_content.json   # 缺附件或缺全文的跳過清單
├── graphify-out/              # Graphify 輸出（graph.html / graph.json / GRAPH_REPORT.md）
├── output/
│   └── hypergraphrag/         # HyperGraphRAG 累積輸出（incremental，不需重跑）
├── visualize/
│   ├── hypergraph_viz.py      # 視覺化腳本（pyvis HTML + matplotlib PNG）
│   └── output/                # 輸出圖檔
├── HyperGraphRAG/             # 上游原始碼（已修改 prompt.py / operate.py / llm.py）
└── report-doc/
```

## 執行流程

### Step 1：同步 Zotero 論文到本地 corpus  `[DONE — 40/40 篇]`

所有 API key 統一放在 `.env`（已加進 `.gitignore`，不會進 repo）：

```bash
nano .env   # 填入 ZOTERO_API_KEY=...
```

腳本透過 `python-dotenv` 自動載入 `.env`，不需要手動 `export`。

```bash
python3 sync_zotero_chatbot.py
```

### Step 2：在 remote 上使用 Graphify 建立一般知識圖  `[ TODO ]`

Graphify 應對 `paper-source/docs/` 跑：

```bash
$graphify /raid/cykuah/projects/HyperGraphRAG/paper-source/docs --mode deep
```

預期輸出到 `graphify-out/`。

### Step 3：用 HyperGraphRAG 建立 hypergraph  `[IN PROGRESS]`

#### 模型選擇

| 模式 | 指令 | 時間（2 篇） | 品質 |
|------|------|-------------|------|
| 快速測試 | `--model gemma3:4b --gleaning 0` | ~7 min | 足夠 |
| 正式品質 | `--model qwen3-coder:30b --gleaning 1` | ~60 min | 高 |

> ⚠️ `qwen3-coder:30b` 是 thinking model，回應含 `<think>` 標籤，
> 已在 `llm.py` 用 `re.sub` strip 掉。

#### Incremental 機制（重要）

`output/hypergraphrag/` 是**累積儲存**，每次 insert 時用 MD5 hash 過濾已處理文件：

```python
# hypergraphrag.py line 284
_add_doc_keys = await self.full_docs.filter_keys(...)
# 已存在的 doc 自動跳過，不會重跑
```

所以可以分批跑，**不需要 rm -rf output/**：

```bash
# Batch 1
python3 run_pipeline.py --limit 5 --model gemma3:4b --gleaning 0

# Batch 2（自動跳過前 5 篇，只跑第 6-15 篇）
python3 run_pipeline.py --limit 15 --model gemma3:4b --gleaning 0

# 全部（最終正式跑）
python3 run_pipeline.py --model qwen3-coder:30b --gleaning 1
```

#### 目前結果（2 篇測試，gemma3:4b）

```
Hyperedges : 336
Entities   : 870  (CONCEPT 271, SYSTEM 139, METHOD 124, CONDITION 92, ...)
≥3-ary     : 187 個
max-ary    : 20-ary
```

### Step 4：視覺化  `[DONE — 腳本就緒]`

```bash
# Stats 快速檢查
python3 visualize/hypergraph_viz.py --stats-only

# 產生報告圖（HTML + PNG）
python3 visualize/hypergraph_viz.py

# 調整參數
python3 visualize/hypergraph_viz.py --min-degree 3 --top-n 40
```

輸出：
- `visualize/output/hypergraph_interactive.html` — 瀏覽器互動圖
- `visualize/output/hypergraph_report.png` — 報告用靜態圖

### Step 5：報告與對比分析  `[ TODO ]`

對比重點：

| 維度 | Graphify | HyperGraphRAG |
|------|----------|---------------|
| 結構 | Binary edges（2 nodes） | n-ary hyperedge（≥3 nodes） |
| 強項 | 社群偵測、概念關聯 | 多重條件同時成立的關係建模 |
| 適用查詢 | 「X 和 Y 有什麼關係？」 | 「當 X, Y, Z 同時發生時，最佳策略？」 |

查詢範例（展示 n-ary 優勢）：

```text
當使用者處於焦慮狀態、在對話初期、且先前回應策略為 validation 時，
下一步最有文獻支持的策略是什麼？
```

## 安裝與驗證

### HyperGraphRAG

```bash
pip install --no-deps -r HyperGraphRAG/requirements.txt
pip install pydantic anyio httpx sniffio regex pypdf2 pyzotero python-dotenv
```

### 已修改的上游檔案（不要覆蓋）

| 檔案 | 修改內容 |
|------|---------|
| `HyperGraphRAG/hypergraphrag/prompt.py` | Entity types 改為 mental health domain；範例換成 chatbot RCT；smart quotes 清除 |
| `HyperGraphRAG/hypergraphrag/operate.py` | 取消註解 `entity_types` 讓 prompt 可以注入 |
| `HyperGraphRAG/hypergraphrag/llm.py` | 加入 `<think>` tag strip（qwen3 thinking model 相容） |

### Ollama 設定

```bash
# /etc/systemd/system/ollama.service.d/override.conf
# OLLAMA_NUM_PARALLEL=1  （A6000 只剩 ~500MB 空閒時用 1，空閒 >4GB 可設 2）
# OLLAMA_KEEP_ALIVE=30m

sudo systemctl daemon-reload && sudo systemctl restart ollama
python3 verify_ollama.py   # 驗證
```

> ⚠️ A6000 (49GB) 載入 qwen3-coder:30b (37GB) 後剩餘 VRAM 有限，
> 其他 HPC 使用者佔用時會出現 500 錯誤。
> 此時改用 `--model gemma3:4b`（3.3GB，可跑在任何 GPU）。

## Entity Types（4 大維度對應）

| Entity Type | 對應維度 | 範例 |
|-------------|---------|------|
| `method` | Tech | Thompson Sampling, QLoRA, contextual bandit |
| `system` | Tech | Woebot, Wysa |
| `framework` | Clinical | CBT, JITAI, DMHI, DTx |
| `condition` | Clinical | MDD, GAD, anxiety |
| `measure` | Clinical | PHQ-9, GAD-7 |
| `study_design` | Methodology | RCT, adaptive trial |
| `dataset` | Methodology | EmpatheticDialogues |
| `safety_mechanism` | Safety | guardrails, crisis detection |
| `concept` | Cross-cutting | therapeutic alliance, dialogue policy |

## 注意事項

- 所有 secret 放 `.env`（已在 `.gitignore`），腳本透過 `python-dotenv` 自動載入
- 不要把 Zotero API key 寫進 repo 或 `CLAUDE.md`
- `paper-source/docs/*.md` 是 Graphify 主輸入；`paper-source/fulltext_contexts.json` 是 HyperGraphRAG 主輸入
- `nomic-embed-text` 只用於 embedding，不要拿來做 generation
- 上游 `HyperGraphRAG/` 已有三處修改，git pull 時需注意不要覆蓋
