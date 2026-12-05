# TCP 協定與程式架構

## 傳輸

- Python `socket.AF_INET` + `socket.SOCK_STREAM`；預設埠 `8765`。
- 每個訊息是一個 UTF-8 JSON object，以 ASCII 換行 `\n` 結束。
- 使用 `sendall()`；`recv(8192)` 取得的任意片段交給 `JsonLines.feed()`。
- 一次 recv 可含多個訊息，也可能只含一部分 UTF-8 字元。先以 bytes 累積至完整換行，再解碼 JSON。
- 每個訊息上限 64 KiB；無效 JSON、超長訊息或缺少字串 `type` 會被拒絕。
- 每五秒 PING/PONG 保持連線並測量往返延遲；伺服器 25 秒未收到資料便判斷連線失效。

## 狀態流程

```text
連線 → WELCOME → LOGIN / REGISTER → LOGIN_OK
    → MATCH → MATCH_WAIT → MATCH_FOUND
    → TEAM_SELECT → TEAM_STATUS → BATTLE_START
    → USE_SKILL → TURN_RESULT → GAME_OVER

戰鬥中斷線 → 30 秒保留 → RESUME → LOGIN_OK + RESUMED
                               ↘ 超時：對手收到 GAME_OVER

選角中斷線 → 30 秒保留 → RESUME
                      ↘ 超時：對手收到 ROOM_CLOSED
```

非法狀態轉移與非法操作回傳 `ERROR`，不修改戰鬥。客戶端只送出選擇意圖，不提供傷害、生命或回合結果。

## 客戶端指令

| type | 主要欄位 | 用途 |
| --- | --- | --- |
| LOGIN | username, guest=true | 快速暱稱登入 |
| LOGIN | username, password | 帳號登入 |
| REGISTER | username, password | 註冊並登入；亦接受 LOGIN + register=true |
| RESUME | token | 寬限期間恢復原 session 與房間 |
| MATCH | size=2 或 3, practice=false | 加入相同規模的配對佇列；practice=true 建立 AI 房間 |
| CANCEL_MATCH | 無 | 退出配對佇列 |
| TEAM_SELECT | team | 提交角色順序與每名角色 1–4 個技能 ID |
| USE_SKILL | actor, skill, target, revision | 提交目前角色的技能與合法目標 |
| LEAVE | 無 | 離開房間；戰鬥中視為棄權 |
| PING | stamp | 連線保活與 RTT 計算 |

提交隊伍範例（角色在陣列中的順序就是前後排）：

```json
{"type":"TEAM_SELECT","team":[{"hero":"knight","skills":["slash","bulwark","rally","bash"]},{"hero":"ranger","skills":["arrow","poison","snipe","wind"]},{"hero":"priest","skills":["light","heal","prayer","cleanse"]}]}
```

一般行動範例：

```json
{"type":"USE_SKILL","actor":"0:ranger","skill":"poison","target":"1:knight","revision":0}
```

`__rest`、`__forward`、`__back` 是所有角色共用的基本行動，目標可省略。全體技能可送出任一合法目標或省略目標；自身技能可送出自身 ID 或省略。伺服器會依技能規格決定最終作用名單。

`actor` 與 `revision` 是官方客戶端必傳欄位，伺服器若收到它們就檢查是否符合當下狀態，以拒絕連點與舊回合操作；省略時仍依伺服器當下行動角色做完整規則驗證，供簡單命令列客戶端使用。伺服器不接受客戶端覆寫 HP、傷害或行動順序。

## 伺服器訊息

`WELCOME`、`LOGIN_OK`、`LOBBY`、`MATCH_WAIT`、`MATCH_CANCELLED`、`MATCH_FOUND`、`TEAM_STATUS`、`BATTLE_START`、`TURN_RESULT`、`GAME_OVER`、`PEER_STATUS`、`RESUMED`、`RESUME_FAILED`、`ROOM_LEFT`、`ROOM_CLOSED`、`PONG`、`ERROR`。

房間訊息包含 `room`、`size`、`you`（0 或 1）、`players`、`ready`、`connected`、`reconnect_left` 及 `turn_remaining`（秒）。戰鬥開始後附上完整的 `state`：

| 欄位 | 意義 |
| --- | --- |
| units | 全部角色的伺服器權威狀態；含 id、owner、pos、hp、max_hp、atk、defense、spd、energy、shield、statuses、skills；DOT 的 status 另含每次結算的 damage |
| active | 當前行動角色 ID，結束時為 null |
| queue | 本回合尚待行動的角色 ID |
| round | 大回合數 |
| revision | 成功行動次數／狀態修訂號 |
| options | 收件者現在可選的技能、合法目標、不可使用原因，以及攻擊技能各目標的 previews；非其回合時為空 |
| last_action | 最近的技能名稱與各目標傷害、護盾、治療，供播放特效 |
| log | 最多 80 條紀錄 |
| finished, winner | 是否結束，以及勝方 0／1；平手為 null |

### 攻擊傷害預覽

可使用的攻擊技能會在 `options[].previews` 以目標 ID 為 key 傳送結算預覽：

```json
{"skill":"arrow","targets":["1:knight"],"reason":"","previews":{"1:knight":{"total":32,"absorbed":6,"damage":26,"remaining_hp":102,"attack":33.8,"defense":9,"multiplier":1.05,"variance":0.98,"vulnerability":0.25}}}
```

數值僅為欄位示意；實際數值依當下戰況計算。`total` 為防禦、強弱化、易傷與四捨五入後的直接傷害；`absorbed` 為護盾吸收；`damage` 為不超過目標剩餘生命的實際扣血；`remaining_hp` 為此直接攻擊後的生命。其餘欄位提供有效攻擊／防禦、技能倍率、本次浮動與易傷比例。不合法、能量不足、站位不符或非攻擊技能的 `previews` 為空物件。

預覽複製當下的伺服器 RNG 狀態，不推進原 RNG。單體技能的任一候選目標都使用下一次抽樣值；全體技能依實際目標結算順序各抽一次。`act()` 使用同一個 `attack_amount()` 公式與原 RNG，故同一戰況下的預覽與 `last_action.impacts` 扣血／吸收值一致；反覆讀取 snapshot、換目標或重連不會重骰。技能新施加的易傷在該次命中後生效，不回頭增加本次傷害。後續行動開始時的 DOT 另行結算。

### 狀態細節與合併

```json
{"name":"poison","power":0.25,"damage":6,"turns":3}
```

`damage` 直接決定此 DOT 每次行動開始時的傷害。舊快照未帶 `damage` 時，中毒回退為 8、燃燒回退為 9。`power` 為強弱化／易傷等效果的比例，DOT 不使用此欄位當作傷害。同名狀態的 `damage`、`power`、`turns` 分別取現存最大值，作為單一效果結算並顯示；過期狀態不參與合併。弱效果不會覆蓋強效果，DOT 不重複扣血。介面使用相同的合併規則，顯示如 `中毒 6 傷害 (3 回合)`、`易傷 +25% (3 回合)`。

## 執行緒與權責

`GameServer` 使用一個 accept 執行緒、每條連線一個 recv 執行緒及一個房間計時執行緒。共享的 session、配對、房間和戰鬥操作以 `RLock` 序列化；單一 socket 的發送另有鎖，避免兩個 JSON 訊息交錯。

`Battle` 不依賴 Pygame、socket、資料庫或系統時間。所有規則都可直接用 unittest 驗證。`GameServer` 處理倒數與離線寬限，`Battle` 處理回合、目標、狀態、傷害與勝負。

`NetworkClient` 在背景執行緒連線、收送、保活及重試，透過 thread-safe queue 與 GUI 溝通。Pygame 主執行緒只處理事件與繪圖，不在畫面上執行阻塞式 connect/recv。斷線時丟棄待發的舊動作，重連後同步完整 snapshot，不重放技能。

單人練習也會建立只監聽 `127.0.0.1` 的實際 TCP 伺服器，客戶端走相同協定；AI 在伺服器選擇合法行動。多人房間不能由客戶端自行宣告變成 AI 或覆寫戰況。

## 與 RPC / REST 的比較

| 方式 | 在本遊戲的適用性 |
| --- | --- |
| 原生 TCP + JSON Lines | 持續雙向連線，可由伺服器主動推送行動結果、對手離線和結算，符合此專題的 socket 學習目標 |
| RPC | 可將 USE_SKILL 抽象成遠端函式，但需另一套框架處理序列化、錯誤與推送；此次手動實作明確訊息協定 |
| REST | 適合角色目錄、帳號或戰績查詢；戰鬥若僅使用 REST，需輪詢或另加推送通道，因此本次不採用 |

## 企劃書對照與實際驗收

| 企劃要求 | 實作 |
| --- | --- |
| Python、Pygame GUI | main.py、game/ui.py |
| AF_INET / SOCK_STREAM、bind/listen/accept/connect | game/server.py、game/network.py |
| 2V2 基礎、3V3 擴充 | 大廳切換規模、分流配對、共用引擎 |
| 每人約 10 技能、裝備最多 4 技 | 6 角色 × 10 技能；選角頁配置 1–4 技 |
| HP / ATK / DEF / SPD / Energy | data.py 定義、engine.py 權威計算 |
| 攻擊、治療、護盾、強弱化、DOT、移位 | engine.py，全由伺服器驗證與結算 |
| UTF-8 JSON、換行分隔、分段接收 | protocol.py 與分段測試 |
| 登入、配對、等待人數、房間 | SQLite 帳號／快速暱稱、LOBBY、MATCH |
| 非法命令處理、勝負、逾時 | ERROR、RuleError、GAME_OVER、45 秒自動休整 |
| 斷線保留／重連／超時棄權 | 30 秒 session token 寬限、RESUME |
| 角色動畫、Spine PNG 序列幀 | 原創程式動畫已內建；PNG 轉接已實作，待使用者提供實際 Spine 匯出檔 |
| 兩台實體電腦測試 | 提供操作步驟；本環境驗證的是同機雙 TCP 客戶端，跨機須於實際區網驗收 |

跨機驗收建議：雙方選同一模式配對 → 送出不同技能 → 比對 HP／回合 → 嘗試能量不足及非法站位 → 中斷其中一端網路並在 30 秒內恢復 → 再次中斷超過 30 秒確認對手獲勝。
