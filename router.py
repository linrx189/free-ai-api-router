#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""免费 AI 接口自动切换路由器（只用 Python 自带库，不用装任何东西）。

AiNiee 或其他 OpenAI 兼容软件指向 http://127.0.0.1:8765/v1 ，
路由器按 config.json 的顺序逐个试免费接口：
- 成功且有正文 -> 直接返回
- 429 限流/额度用完、401/403 密钥问题、404 模型下线、5xx、超时、空回复
  -> 自动切到下一个备用接口，并把出问题的接口冷却一段时间
"""
import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
    CONFIG = json.load(f)

cooldown_until = {}  # provider name -> unix time


def log(msg):
    print(time.strftime("[%H:%M:%S]"), msg, flush=True)


def call_provider(provider, payload):
    body = dict(payload)
    body["model"] = provider["model"]
    body["stream"] = False
    headers = {"Content-Type": "application/json", "User-Agent": "free-ai-router/1.0"}
    key = (provider.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(
        provider["base_url"].rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=provider.get("timeout", 120)) as resp:
        return resp.status, resp.headers, resp.read()


def extract_text(raw):
    try:
        data = json.loads(raw.decode("utf-8", errors="ignore"))
        msg = data["choices"][0]["message"]
        return (msg.get("content") or "").strip()
    except Exception:
        return ""


def cooldown_seconds(status, headers, raw):
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after:
        try:
            return min(float(retry_after), 3600)
        except ValueError:
            pass
    text = raw.decode("utf-8", errors="ignore").lower() if raw else ""
    if any(k in text for k in ("quota", "daily", "exhausted", "insufficient", "额度", "上限")):
        return 3600  # 当天额度没了，冷却 1 小时再试
    if status == 429:
        return 60
    if status in (401, 403, 404):
        return 1800  # 密钥不对或模型下线，半小时内不再试
    return 30


def route(payload):
    errors = []
    now = time.time()
    providers = [p for p in CONFIG["providers"] if p.get("enabled", True)]
    # 没冷却的排前面，都在冷却时也硬试一遍（顺序不变）
    ordered = sorted(providers, key=lambda p: cooldown_until.get(p["name"], 0) > now)
    for provider in ordered:
        name = provider["name"]
        if provider.get("needs_key") and not (provider.get("api_key") or "").strip():
            continue
        try:
            status, headers, raw = call_provider(provider, payload)
            text = extract_text(raw)
            if status == 200 and text:
                log(f"✓ {name} 成功")
                return 200, raw, name
            wait = cooldown_seconds(status, headers, raw)
            cooldown_until[name] = time.time() + wait
            errors.append(f"{name}: HTTP {status} 空回复或异常，冷却 {int(wait)} 秒")
            log(f"✗ {name} HTTP {status}，切备用（冷却 {int(wait)} 秒）")
        except urllib.error.HTTPError as e:
            raw = e.read()
            wait = cooldown_seconds(e.code, e.headers, raw)
            cooldown_until[name] = time.time() + wait
            errors.append(f"{name}: HTTP {e.code}，冷却 {int(wait)} 秒")
            log(f"✗ {name} HTTP {e.code}，切备用（冷却 {int(wait)} 秒）")
        except Exception as e:
            cooldown_until[name] = time.time() + 30
            errors.append(f"{name}: {e}")
            log(f"✗ {name} 连接失败 {e}，切备用")
    body = json.dumps(
        {"error": {"message": "所有免费接口都暂时不可用：" + "；".join(errors), "type": "all_providers_failed"}},
        ensure_ascii=False,
    ).encode("utf-8")
    return 503, body, None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, status, raw):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            raw = json.dumps({"object": "list", "data": [{"id": "free-auto", "object": "model"}]}).encode()
            self.send_json(200, raw)
        elif self.path.rstrip("/").endswith("/health"):
            now = time.time()
            state = {
                p["name"]: ("冷却中" if cooldown_until.get(p["name"], 0) > now else "可用")
                for p in CONFIG["providers"] if p.get("enabled", True)
            }
            self.send_json(200, json.dumps(state, ensure_ascii=False).encode("utf-8"))
        else:
            self.send_json(404, b'{"error":"not found"}')

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self.send_json(400, b'{"error":"bad json"}')
            return
        want_stream = bool(payload.get("stream"))
        status, raw, used = route(payload)
        if status == 200 and want_stream:
            text = extract_text(raw)
            chunk = {
                "id": "chatcmpl-free-auto", "object": "chat.completion.chunk",
                "model": "free-auto",
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            }
            sse = ("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\ndata: [DONE]\n\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Content-Length", str(len(sse)))
            self.end_headers()
            self.wfile.write(sse)
            return
        self.send_json(status, raw)


if __name__ == "__main__":
    port = CONFIG.get("port", 8765)
    log(f"免费接口路由器已启动：http://127.0.0.1:{port}/v1  模型名填 free-auto")
    log("顺序：" + " -> ".join(p["name"] for p in CONFIG["providers"] if p.get("enabled", True)))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
