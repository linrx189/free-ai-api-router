# Free AI API Router / 免费 AI 接口路由器

把多个免费（或便宜）的 OpenAI 兼容接口排成一队，本地开一个统一入口。第一个接口额度用完、限流、报错或没回复，自动切到下一个，并把出问题的接口冷却一段时间再试。只用 Python 自带库，不用装任何东西。

A tiny local router that lines up several free OpenAI-compatible API providers. When one runs out of quota, gets rate-limited, errors, or returns an empty reply, it automatically falls over to the next one and cools the failing provider down before retrying. Pure Python standard library, zero dependencies.

## 为什么做这个 / Why

做游戏中文翻译批量跑文本时，单个免费接口的额度很快用完，半路停下来换接口很耽误事。这个路由器让翻译工具只认一个本地地址，接口切换在后台自动完成。

When translating game text in bulk, a single free provider's quota runs out fast. This router gives your tools one stable local endpoint and handles provider failover in the background.

## 用法 / Usage

1. 把 `config.example.json` 复制为 `config.json`，按顺序填上你的接口地址、模型名和密钥（没有密钥的接口把 `needs_key` 设为 `false`）。
2. 运行：`python router.py`
3. 在 AiNiee 或其他 OpenAI 兼容软件里填：
   - 接口地址 / Base URL: `http://127.0.0.1:8765/v1`
   - 模型名 / Model: `free-auto`

Copy `config.example.json` to `config.json`, fill in your providers in priority order, run `python router.py`, then point AiNiee or any OpenAI-compatible client at `http://127.0.0.1:8765/v1` with model `free-auto`.

## 切换规则 / Failover rules

- 成功且有正文 → 直接返回 / Success with non-empty content is returned as-is.
- 429 限流 → 冷却 60 秒切下一个；错误信息带 quota/daily/exhausted 等字样（当天额度没了）→ 冷却 1 小时。
- 401/403 密钥问题、404 模型下线 → 冷却 30 分钟。
- 5xx、超时、连接失败、空回复 → 冷却 30 秒切下一个。
- 服务端给了 `Retry-After` 就按它冷却（上限 1 小时）。
- 全部接口都在冷却时，仍按原顺序硬试一遍；全失败返回 503 并列出每个接口的错误。

- HTTP 429 cools down 60s (1 hour if the error mentions quota/daily/exhausted).
- 401/403/404 cool down 30 minutes; 5xx, timeouts and empty replies 30 seconds.
- `Retry-After` headers are honoured (capped at 1 hour).
- If every provider fails, you get a 503 listing each provider's error.

## 其他 / Extras

- `GET /v1/models` 返回 `free-auto`，方便客户端选模型。
- `GET /health` 看每个接口当前是可用还是冷却中。
- 支持流式请求（内部等完整回复后一次性以 SSE 形式返回）。
- 密钥只存在你自己的 `config.json` 里，不要把填好密钥的配置文件发给任何人或提交到公开仓库。

- `GET /v1/models` lists `free-auto`; `GET /health` shows per-provider state.
- Streaming requests are supported (the full reply is returned as one SSE chunk).
- Keep your filled-in `config.json` private; never commit real keys.

## 作者 / Author

Geek Mod Creation Studio — 做 Ren'Py 游戏中文翻译模组。Patreon: https://www.patreon.com/linrui110
