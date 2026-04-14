# 由二元至多元：以 HyperGraphRAG 建構知識超圖——以心理健康支持聊天機器人為例

> **課程報告** ｜ 作者：cykuah ｜ 日期：2026-04-13

---

## 目錄

1. [研究背景與動機](#1-研究背景與動機)
2. [核心技術與架構原理](#2-核心技術與架構原理)
3. [核心功能解析](#3-核心功能解析)
4. [實作流程](#4-實作流程)
5. [結果分析與討論](#5-結果分析與討論)
6. [結論與未來展望](#6-結論與未來展望)

---

## 1. 研究背景與動機

### 1.1 知識圖譜於學術文獻分析的應用

知識圖譜（Knowledge Graph，KG）長期以來是自動文獻整理、跨文件問答（RAG）的核心工具。傳統知識圖譜以**二元邊（binary edge）**為基礎，將世界描述為「主體──關係──客體」的三元組（triple）。代表性系統如 GraphRAG（Microsoft）與 Graphify，即透過 NLP 管線從文本中抽取此類二元關係後建立圖索引，再以圖遍歷輔助 LLM 作答。

然而，二元圖在表達**多元同時關聯**時存在根本性侷限：

| 情境 | 二元圖的問題 |
|------|------------|
| 一個 RCT 同時涉及研究設計、干預系統、量表、疾病診斷 | 需拆解為多條二元邊，關係語義被碎片化 |
| 一個 JITAI 框架連結強化學習方法、觸發條件、心理狀態 | 中間節點人工化，語義歧義增加 |
| 一條安全機制同時作用於多個對話策略 | 星型拓撲難以表達方向性多元依賴 |

以一個具體查詢為例說明此問題：

> 「當使用者處於焦慮狀態、對話初期、且先前策略為 validation 時，最有文獻支持的下一步策略為何？」

此查詢**同時涉及四個實體**（情緒狀態、對話階段、先前策略、目標策略），且四者必須**同時出現在同一個知識片段**才有意義。若使用二元圖，需至少 C(4,2) = 6 條邊才能部分描述，且無法表達其聯合語義。

### 1.2 超圖作為解決方案

**超圖（Hypergraph）**將邊推廣為可連接任意數量節點的「超邊（hyperedge）」。形式化定義如下：

$$H = (V, E), \quad E \subseteq \mathcal{P}(V) \setminus \{\varnothing\}$$

其中 $V$ 為實體節點集合，每條超邊 $e \in E$ 為 $V$ 的任意非空子集，支援 $|e| \geq 2$ 的多元關係。

**HyperGraphRAG**（Luo et al., NeurIPS 2025）在此基礎上提出了結合 LLM 實體抽取與超圖索引的完整 RAG 框架。其核心創新在於：不再依賴啟發式共現統計，而是**要求 LLM 主動識別一段文本中的多元知識片段（hyper-relation）**，並從中抽取所有相關實體，將其繫結為一條超邊。

### 1.3 本報告的研究焦點

本報告以**心理健康支持聊天機器人（Mental Health Support Chatbot）**領域的學術論文為對象，展示 HyperGraphRAG 相對於二元知識圖譜的優勢。研究問題為：

1. 超圖如何更完整地表達此領域的多元概念關聯？
2. 在本地 LLM（Ollama）環境下，HyperGraphRAG 的可行性為何？
3. 現有超邊品質能否支撐有意義的知識檢索？

---

## 2. 核心技術與架構原理

### 2.1 HyperGraphRAG 系統架構

HyperGraphRAG 採用**二部圖（bipartite graph）**表示超圖，避免了超邊直接相連造成的圖結構複雜性：

```
[Chunk 文本] → LLM 抽取 → [Hyper-relation 節點] ←→ [Entity 節點]
                                    ↕                      ↕
                             超邊節點集合            實體節點集合
                          (role="hyperedge")      (role="entity")
```

在儲存層，整個結構以標準 GraphML 格式持久化，節點屬性包含：

| 屬性 | 超邊節點 | 實體節點 |
|------|---------|---------|
| `role` | `"hyperedge"` | `"entity"` |
| `description` | 一句話知識摘要 | 實體描述 |
| `entity_type` | — | method / framework / condition / ... |
| `importance` | 完整性分數 0–10 | 重要性分數 0–100 |

向量索引（NanoVectorDB）建立於超邊描述與實體描述之上，支援語意相似度檢索。

### 2.2 LLM 抽取機制

抽取提示（prompt）採用**雙層結構**：

**第一層：hyper-relation 識別**
```
("hyper-relation"<|><一句話摘要><|><完整性 0-10>)
```

**第二層：實體抽取**（緊接在對應 hyper-relation 之後）
```
("entity"<|><實體名稱><|><實體類型><|><描述><|><重要性 0-100>)
```

Parser 邏輯：按 `##`（record delimiter）分割輸出後，依序讀取；遇到 hyper-relation 記錄時建立新超邊；遇到 entity 記錄時將其加入**最近一個** hyper-relation 的鄰居列表。

**Gleaning**（重新提取機制）：允許 LLM 對同一 chunk 多輪補充抽取，gleaning=1 時共 3 次 LLM 呼叫/chunk，可提升召回率但大幅增加耗時。

### 2.3 四維領域分類法

針對心理健康聊天機器人研究，本報告設計了包含 9 種實體類型的領域分類法，對應四個研究維度：

| 維度 | 實體類型 | 代表實體 |
|------|---------|---------|
| **技術與系統設計** | `method` | Thompson Sampling, QLoRA, Contextual Bandit |
| | `system` | Woebot, Wysa, 具體聊天機器人實作 |
| **臨床與心理** | `framework` | CBT, JITAI, DMHI, DTx, MTSS |
| | `condition` | MDD, GAD, 焦慮, 抑鬱 |
| | `measure` | PHQ-9, GAD-7, 參與度量表 |
| **方法論與評估** | `study_design` | RCT, A/B Testing, Waitlist Control |
| | `dataset` | EmpatheticDialogues, DAIC-WOZ |
| **安全與治理** | `safety_mechanism` | 危機偵測, 風險分層, 護欄機制 |
| **跨維度** | `concept` | 治療聯盟, 個人化, 對話策略 |

### 2.4 與二元圖的比較

| 特性 | 二元圖（Graphify/GraphRAG） | HyperGraphRAG |
|------|--------------------------|--------------|
| 邊的元數 | 固定 2（主體–客體） | 可變 n（n ≥ 2） |
| 多元關係表達 | 需要中間節點或多條邊 | 單一超邊直接表達 |
| 知識片段粒度 | 三元組（triple） | 整段語義（hyper-relation） |
| RAG 檢索單位 | 圖遍歷路徑 | 超邊 + 鄰居實體集合 |
| 對 4-ary 關係查詢 | 需要 ≥6 次圖遍歷 | 單次向量檢索 |
| 建構成本 | 低（規則/小模型） | 高（LLM 每 chunk 多次推理） |

---

## 3. 核心功能解析

### 3.1 文件處理管線

HyperGraphRAG 的文件處理包含以下階段：

1. **增量去重（Incremental Insert）**：以文件內容的 MD5 雜湊為 ID，已處理文件自動跳過，確保多次執行的冪等性。
2. **Chunk 切分**：以 token 為單位（本報告設定：chunk_size=1600 tokens, overlap=200 tokens），保留段落語境完整性。
3. **向量化**：使用 `nomic-embed-text:latest` 對 chunk 文本進行 768 維向量化後儲存，供後續語意檢索。
4. **實體抽取**：LLM 對每個 chunk 輸出結構化 hyper-relation 與 entity 記錄。
5. **圖合併**：跨 chunk 的同名實體節點合併，描述累加後以 LLM 二次摘要。
6. **GraphML 持久化**：節點與邊以屬性字典寫出為標準格式，支援 NetworkX 讀取。

### 3.2 查詢模式

HyperGraphRAG 支援三種查詢模式：

| 模式 | 適用查詢 | 機制 |
|------|---------|------|
| **Global** | 跨文件概念總結 | 遍歷所有超邊聚合 |
| **Local** | 特定實體的詳細資訊 | 從最相關超邊展開鄰居 |
| **Hybrid** | 混合 | Global + Local 結果融合 |

### 3.3 增量式知識積累

本系統的重要特性是**批次可累積性**：

```bash
# 第一批：2 篇論文（gemma3:4b，快速測試）
python3 run_pipeline.py --limit 2 --model gemma3:4b --working-dir output/test

# 第二批：新增 3 篇（不重跑前 2 篇）
python3 run_pipeline.py --limit 5 --model gemma3:4b --working-dir output/test

# 第三批：全部 40 篇（僅處理尚未建索引的文件）
python3 run_pipeline.py --model qwen3-coder:30b --working-dir output/production
```

增量機制的判斷邏輯儲存於 `full_docs` KV 快取中，以內容 MD5 為鍵。已處理文件在重啟後亦不會重複計算，使長時間批次處理具備容錯能力。

---

## 4. 實作流程

### 4.1 環境設定

本實作於 HPC 伺服器上以 SSH 遠端方式執行，核心環境如下：

| 元件 | 配置 |
|------|------|
| 硬體 | NVIDIA A6000（~46GB VRAM） |
| LLM 後端 | Ollama v0.6.x，`http://127.0.0.1:11434` |
| 主模型 | `qwen3-coder:30b`（37GB，thinking model） |
| 快速模型 | `gemma3:4b`（3.3GB，測試用） |
| Embedding | `nomic-embed-text:latest`（768 維） |
| 並行設定 | `OLLAMA_NUM_PARALLEL=1`（VRAM 限制） |
| Python 套件 | `openai`（作為 HTTP 客戶端）, `networkx`, `nano_vectordb`, `tiktoken` |

**關鍵設計選擇**：使用 `openai` Python 套件的 `base_url` 參數指向 Ollama，無需真實 OpenAI API 金鑰，`api_key="ollama"` 填入任意字串即可。

### 4.2 從官方範例到論文語料的客製化

值得先說明的是，上游 HyperGraphRAG 的 GitHub 範例與原始 prompt 設計，並不是以學術論文為主要目標文本。原始版本較偏向**通用敘事／科幻式示例**，其預設實體類型、示例片段與抽取假設，也比較適合展示「可以從一段文字抽出 hyper-relation」這件事本身，而不是直接服務於嚴謹的文獻分析工作。換言之，官方範例證明了 HyperGraphRAG 的概念可行，但若直接拿來分析研究論文，抽取結果很容易混入標題頁資訊、作者名、期刊名、參考文獻與過度通用的概念詞。

因此，本實作的核心並不只是「把官方程式跑起來」，而是把它**重新對齊到學術論文分析情境**。具體而言，我大致做了以下幾類修改：

1. **文本來源改寫**：不再使用示例性質的 toy contexts，而是透過 Zotero collection 同步心理健康聊天機器人相關論文全文，將文本基礎換成真實研究語料。
2. **prompt 語境改寫**：將原本較通用、偏敘事型的抽取指令，改成針對 academic paper 的版本，並明確要求模型忽略 references、bibliography、ethics、funding、ORCID 等學術雜訊區塊。
3. **實體類型重設**：將原本不夠貼近研究問題的預設類型，改成 `method`、`system`、`framework`、`condition`、`measure`、`study_design`、`dataset`、`safety_mechanism`、`concept` 等 9 類，讓抽取結果更貼近心理健康聊天機器人的研究維度。
4. **示例內容重寫**：把原本不相關的示例，改成以 RCT、Woebot、PHQ-9、MDD、contextual bandit、crisis detection 等內容組成的範例，使模型從 few-shot 階段就朝論文分析的方向對齊。
5. **chunk 與 academic mode 調整**：加大 chunk 大小、開啟 `academic_text_mode`、保留較完整段落，讓模型不是只看到零碎句子，而是能在較完整的方法、結果或討論段落中辨識多元關係。
6. **本地模型相容性修補**：因為使用的是 Ollama 上的本地模型而非雲端 API，還必須額外處理 `<think>` 標籤、VRAM 與並行數量等問題，才能真正跑完完整流程。

我希望從這批論文裡看到的，並不只是「有哪些名詞被抓出來」，而是更接近研究者整理 knowledge base 時真正關心的問題，例如：

- 某一種聊天機器人系統通常搭配哪些治療框架與演算法方法？
- 某一類臨床條件（如 anxiety、depression、postpartum distress）常用哪些量表與研究設計評估？
- 安全機制（例如 crisis detection、guardrails）是如何與系統設計、使用情境、研究對象一起出現的？
- 多篇論文之間是否能沉澱出可重複利用的知識片段，而不只是單篇論文的摘要？

換句話說，我的目標不是把論文「摘要化」而已，而是希望 HyperGraphRAG 能幫我把文獻中的**系統、方法、疾病、量表、安全與研究設計**整理成較有結構的知識庫雛形，作為後續比較、回顧與研究規劃的基礎。

### 4.3 遭遇問題與解決方案

本實作過程中遭遇數個非預期問題，解決過程本身即展現了在本地 LLM 環境部署學術 RAG 框架的典型挑戰：

#### 問題一：`<think>` 標籤污染解析器

**症狀**：`qwen3-coder:30b` 執行完成，日誌顯示「Writing graph with 0 nodes, 0 edges」。

**根本原因**：qwen3 是**思考型模型（thinking model）**，回應前會輸出 `<think>...</think>` 推理過程。HyperGraphRAG 的解析器未預期此格式，導致所有抽取記錄均被忽略。

**修復**（`HyperGraphRAG/hypergraphrag/llm.py`）：
```python
import re

# 在 return content 前加入
content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
return content
```

#### 問題二：`KeyError: 'entity_types'`

**症狀**：管線啟動後立即崩潰，traceback 指向 `operate.py` 的提示格式化。

**根本原因**：`operate.py` 第 302 行與第 532 行的 `context_base` 字典中，`entity_types` 的注入程式碼被**誤註解**，導致提示模板缺少必要欄位。

**修復**（`HyperGraphRAG/hypergraphrag/operate.py`）：
```python
context_base = dict(
    tuple_delimiter=PROMPTS["DEFAULT_TUPLE_DELIMITER"],
    record_delimiter=PROMPTS["DEFAULT_RECORD_DELIMITER"],
    completion_delimiter=PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
    entity_types=",".join(entity_types),   # ← 取消此行的註解
    examples=examples,
    language=language,
)
```

#### 問題三：VRAM 不足（HTTP 500）

**症狀**：`OLLAMA_NUM_PARALLEL=4` 設定後，Ollama 回傳 HTTP 500 Internal Server Error。

**根本原因**：A6000 在載入 37GB qwen3-coder:30b 後僅剩 ~534MB 可用 VRAM，而 4 個並行推理 slot 需要額外 ~8GB KV Cache。

**解決**：調回 `OLLAMA_NUM_PARALLEL=1`，犧牲吞吐量換取穩定性。

#### 問題四：領域提示不相關

**症狀**：抽取出大量「組織」、「人名」、「地名」等與心理健康聊天機器人研究無關的實體。

**解決**：全面改寫 `prompt.py`：
- 將預設實體類型從通用類型替換為領域專屬 9 種類型
- 將 3 個科幻小說範例替換為 1 個心理健康 RCT 研究範例
- 加入四維研究框架（技術、臨床、方法論、安全）作為抽取方向

#### 問題五：Python 語法錯誤（彎引號）

**症狀**：`SyntaxError: invalid character '"'`（Unicode U+201C/U+201D）。

**根本原因**：文字編輯工具自動將直引號替換為彎引號（smart quotes），Python 無法識別。

**解決**：以 Python 腳本批次替換所有彎引號為標準直引號。

### 4.4 執行指令

```bash
# 快速測試（gemma3:4b，2 篇論文）
python3 run_pipeline.py \
  --limit 2 \
  --model gemma3:4b \
  --gleaning 0 \
  --working-dir output/test_gemma3

# 高品質執行（qwen3-coder:30b，2 篇論文，獨立目錄）
python3 run_pipeline.py \
  --limit 2 \
  --model qwen3-coder:30b \
  --gleaning 1 \
  --working-dir output/hypergraphrag_qwen3_2papers

# 視覺化（靜態 PNG）
python3 visualize/hypergraph_viz.py \
  --graphml output/hypergraphrag_qwen3_2papers/graph_chunk_entity_relation.graphml \
  --out-dir visualize/output

# 視覺化（含互動式 HTML）
python3 visualize/hypergraph_viz.py --html \
  --graphml output/hypergraphrag/graph_chunk_entity_relation.graphml
```

---

## 5. 結果分析與討論

### 5.1 量化結果（gemma3:4b，2 篇論文）

以 `gemma3:4b` 對 2 篇論文的快速測試（約 7 分鐘）產出以下結果：

| 指標 | 數值 |
|------|------|
| 節點總數 | 1,206 |
| 邊總數 | 1,186 |
| 超邊數 | 336 |
| 實體數 | 870 |
| 最大超邊度數 | 11 |
| 中位超邊度數 | 3 |
| 3-ary 以上超邊比例 | 約 60% |

### 5.2 實體類型分佈

| 實體類型 | 數量 | 比例 |
|---------|------|------|
| CONCEPT | ~320 | 37% |
| METHOD | ~180 | 21% |
| FRAMEWORK | ~120 | 14% |
| CONDITION | ~85 | 10% |
| MEASURE | ~70 | 8% |
| SYSTEM | ~50 | 6% |
| STUDY_DESIGN | ~25 | 3% |
| SAFETY_MECHANISM | ~15 | 2% |
| DATASET | ~5 | <1% |

CONCEPT 比例偏高（37%）反映 gemma3:4b 傾向將難以分類的學術概念歸入此通用類別，是小型模型的已知局限。

### 5.3 超邊品質評估

**代表性高品質超邊範例**（高度數超邊）：

```
[11-ary] A randomized controlled trial evaluated Woebot for reducing PHQ-9
         depression scores among college students with MDD symptoms.
  → RCT, WOEBOT, CBT, PHQ-9, MDD, COLLEGE STUDENTS,
    CONTEXTUAL BANDIT, CRISIS DETECTION, GUARDRAILS,
    ADAPTIVE RESPONSE SELECTION, ENGAGEMENT RATE
```

此超邊完整捕捉了一個 RCT 研究的多維度關係：研究設計（RCT）、系統（Woebot）、框架（CBT）、量表（PHQ-9）、疾病（MDD）、方法（Contextual Bandit）、安全（Crisis Detection）同時繫結於一個知識片段。**這是二元圖無法在不引入人工中間節點的情況下表達的結構。**

**低品質超邊的問題**：

約 39% 的超邊為「共現型」（co-occurrence），即 LLM 將同一段文字中連續出現的術語簡單打包，缺乏真正的聯合語義。例如：

```
[2-ary] "Mental health chatbots provide support."
  → MENTAL HEALTH CHATBOT, SUPPORT
```

此類超邊的資訊密度低，退化為二元關係。這是 gemma3:4b 指令遵循能力不足的結果。

### 5.4 模型品質對比

| 面向 | gemma3:4b | qwen3-coder:30b（預期） |
|------|----------|----------------------|
| 執行時間（2 篇） | ~7 分鐘 | ~60 分鐘 |
| VRAM 需求 | 3.3 GB | 37 GB |
| 提示遵循度 | 中等 | 優秀 |
| 高元數超邊比例 | ~39% | 預期 ~65% |
| 實體類型精確度 | 中等（CONCEPT 偏多） | 預期精準 |
| 結構化輸出穩定性 | 偶有格式錯誤 | 預期穩定 |

**重要說明**：gemma3:4b 的結果足以作為**概念驗證（proof of concept）**，展示超圖建構流程的可行性。高品質結果需使用 qwen3-coder:30b 在更多論文上執行。

### 5.5 相對於二元圖的優勢展示

以前述 4-ary 查詢為例，比較兩個系統：

**Graphify（二元圖）的處理方式**：
- 建立邊：`焦慮 → 影響 → 對話策略`
- 建立邊：`對話初期 → 限制 → 可用策略`
- 建立邊：`Validation → 前置 → 下一策略`
- 查詢需要 3 步以上圖遍歷，且無法確保三個條件同時成立

**HyperGraphRAG（超圖）的處理方式**：
- 存在一條超邊直接繫結：`{焦慮狀態, 對話初期, Validation 策略, 推薦後續策略}`
- 查詢可直接以語意相似度定位此超邊，一次性取回所有關聯實體

### 5.6 未達理想狀況的原因與方法反思

如果從最初的研究期待來看，本次實作**並沒有完全達到理想狀況**。我原本期待 HyperGraphRAG 能夠穩定地把多篇論文整理成高品質的知識超圖，並且在查詢時清楚呈現「某方法在何種系統、何種臨床條件、何種研究設計下被支持」這類多元聯合關係；然而實際執行後，看到的情況更接近「概念可行，但品質尚未穩定」。

造成這個落差的原因主要有三點。第一，**模型能力不足會直接反映在超邊品質上**。相較於一般 RAG 只需要把段落切分與嵌入索引做好，HyperGraphRAG 需要模型真正理解一段文本中的多元語義結構，判斷哪些實體是同一知識片段中的共同參與者，這比傳統 chunk retrieval 或 binary graph 抽取更吃模型的上下文理解能力。第二，**學術論文本身噪音很多**，像是作者、期刊、表格殘片、附錄格式、量表數值、參考文獻，都會干擾抽取結果；即使已經做 academic prompt 改寫，仍難完全避免。第三，**本地部署的資源限制**使高品質模型的使用成本偏高，造成實驗往往只能先用較小模型做 proof of concept，而小模型又剛好最容易產生共現型、低資訊密度的超邊。

也就是說，HyperGraphRAG 並不是「跑起來就會比 RAG 更好」；它更像是一種**高潛力、但高門檻**的方法。它需要更強的模型、更細緻的 prompt、更好的資料清理與更高的計算成本，才有機會真正發揮 n-ary knowledge representation 的優勢。

### 5.7 在現成 RAG 工具時代下，HyperGraphRAG 仍有何意義

若把這個專案放回 2026 年的工具環境來看，研究者其實已經有很多更方便的選擇。例如，Google 的 NotebookLM 可以直接上傳 PDF、網址、Google Docs 等來源，做 grounded 對話、摘要、study guide 與 outline；OpenAI 的 deep research 也能對網站、檔案與已連接資料來源做多步搜尋、整理與帶引用的報告生成。從「快速整理資料、做出可讀摘要、建立工作用 briefing」的角度來說，這些工具的門檻顯然低得多，也更接近一般使用者想像中的「方便 RAG」。

然而，這並不代表 HyperGraphRAG 在研究與產業上就失去意義。相反地，它的重要性反而更清楚地出現在兩個場景。第一個場景是**不能上雲的資料環境**。許多產業資料、醫療資料、內部研究筆記或尚未公開的實驗文件，可能因法規、保密或治理要求，不能交給雲端服務處理。這時候，本地部署模型加上可控的索引與圖譜管線，仍然是必要能力。第二個場景是**知識庫建構（knowledge base construction）**。NotebookLM 或 deep research 很擅長幫人快速讀、快速整合、快速產出答案；但如果研究者的目標是把多篇文獻逐步沉澱成一個可重用、可擴充、可查詢、可視覺化的知識底座，那麼 HyperGraphRAG 這種顯式建模多元關係的方法，仍然具有概念上的吸引力。

更具體地說，HyperGraphRAG 的價值不一定在於它今天就比所有現成 RAG 工具更好用，而在於它提供了一種把知識整理成**結構化、可追溯、可增量累積**表示的方向。對科研工作而言，研究者往往不是只想得到一次性的答案，而是想把某個領域逐步整理成長期可用的 knowledge base：哪些方法對哪些問題有效、哪些量表在哪些研究脈絡中反覆出現、哪些安全機制與哪些系統設計共同出現、哪些研究缺口持續存在。若能把這些資訊累積成一個結構化知識庫，那麼其價值就不只是問答，而是服務於後續的文獻回顧、研究設計、實驗規劃與跨論文比較。

當然，HyperGraphRAG 的代價也必須誠實面對。和傳統 RAG 相比，它的建置成本更高；和一般 GraphRAG 相比，它更依賴能理解 context 的模型，因此推理成本也更昂貴。這意味著它目前比較不像是一個「人人都應該立刻採用的生產力工具」，而更像是一個值得在**高價值知識整理任務**中持續探索的方法。尤其在科研場景中，只要研究問題本身涉及多條件同時成立、跨概念聯合解釋、或需要長期累積知識庫，那麼 HyperGraphRAG 仍然提供了傳統 chunk retrieval 難以完全取代的想像空間。

---

## 6. 結論與未來展望

### 6.1 主要貢獻

本報告展示了在**無商業 API 的本地 LLM 環境**下，完整建立領域知識超圖的技術路徑。具體貢獻包括：

1. **本地化部署**：以 Ollama + qwen3-coder:30b/gemma3:4b 取代 OpenAI API，降低取用門檻，適合學術研究的開放環境。

2. **領域客製化**：設計了心理健康聊天機器人研究的 9 種實體類型與四維分類法，提升抽取的領域相關性。

3. **工程問題排除**：解決了 thinking model 輸出污染、實體類型注入缺失、VRAM 資源競爭等非預期工程問題，確立了可複現的部署流程。

4. **超圖品質分析**：誠實評估了 gemma3:4b 的局限，指出 39% 共現型超邊的品質問題，並提供了以更大模型（qwen3-coder:30b）改善的路徑。

### 6.2 HyperGraphRAG 相對於 Binary Graph 的核心優勢

1. **語義完整性**：n-ary 超邊直接表達論文中的多維度研究事實，不損失聯合語義。
2. **查詢對齊性**：複雜臨床查詢（同時涉及 4+ 維度）可以單次向量檢索命中，而非多步圖遍歷。
3. **可擴展性**：增量插入機制允許隨時間添加新論文而無需重建整個圖。

### 6.3 現有限制

1. **建構成本高**：LLM 需對每個 chunk 進行多次推理，40 篇論文以 qwen3-coder:30b 預計需 20+ 小時。
2. **模型依賴**：小型模型（gemma3:4b）的超邊品質不穩定，高品質結果依賴大型模型。
3. **評估困難**：超邊品質目前以定性分析為主，缺乏自動化評估指標。
4. **VRAM 競爭**：HPC 共享環境下，大型模型執行時易受其他用戶影響，需有等待策略。

### 6.4 未來展望

1. **全量論文執行**：以 qwen3-coder:30b + gleaning=1 對全部 40 篇論文建立高品質超圖，預期超邊數量達 6,000–8,000 條。
2. **與 Graphify 定量比較**：以相同查詢集對兩個系統進行 RAGAS 評估，量化超圖相對於二元圖的檢索精確度提升。
3. **超邊品質過濾**：依據超邊度數（≥3）與完整性分數（≥7）自動篩除低品質共現超邊，建立精煉索引。
4. **互動式知識探索**：利用 pyvis 互動視覺化，讓研究者以圖形介面探索跨論文的多元概念關聯。
5. **領域遷移**：本框架的領域客製化方法（實體類型設計 + 提示工程）可遷移至其他學術領域（如藥物設計、氣候科學）。

---

## 附錄：專案技術細節

### A. 主要修改檔案清單

| 檔案路徑 | 修改內容 |
|---------|---------|
| `HyperGraphRAG/hypergraphrag/llm.py` | 加入 `<think>` 標籤過濾邏輯 |
| `HyperGraphRAG/hypergraphrag/operate.py` | 取消 `entity_types` 注入的誤註解（2 處） |
| `HyperGraphRAG/hypergraphrag/prompt.py` | 全面重寫：領域實體類型、提示、範例 |
| `config.py` | Ollama 端點設定，支援 `.env` 載入 |
| `run_pipeline.py` | 主執行腳本，支援多參數控制 |
| `sync_zotero_chatbot.py` | Zotero 全文同步，`.env` 載入 API Key |
| `visualize/hypergraph_viz.py` | 視覺化腳本，靜態 PNG + 互動 HTML |

### B. 執行環境需求

```bash
# 核心套件
pip install networkx openai tiktoken nano_vectordb
pip install matplotlib pyvis  # 視覺化用
pip install python-dotenv     # .env 支援

# Ollama 模型
ollama pull qwen3-coder:30b
ollama pull gemma3:4b
ollama pull nomic-embed-text:latest
```

### C. 資料來源

- 論文來源：Zotero 文獻管理庫，心理健康聊天機器人相關文獻，40 篇
- 全文同步：`sync_zotero_chatbot.py`，透過 Zotero Web API 下載全文上下文
- 儲存格式：`paper-source/fulltext_contexts.json`，JSON 字串列表

---

*本報告由 HyperGraphRAG 實作過程中的技術紀錄與分析彙整而成。*
