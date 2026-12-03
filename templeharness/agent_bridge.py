"""Run a bounded vLLM or Gemini tool session against TempleHarness MCP."""

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote, urlsplit

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import ROOT


@dataclass
class Call:
    name: str
    args: dict
    id: str | None


def start_session(state, generation=None, session_disk=None):
    args = ["-m", "templeharness.mcp_server", "--state", str(state)]
    if generation:
        args.extend(["--generation", generation])
    if session_disk:
        args.extend(["--session-disk", str(session_disk)])
    return stdio_client(StdioServerParameters(command=sys.executable, args=args, cwd=str(ROOT),
                                              env=dict(os.environ)))


def tool_record(result):
    data = result.model_dump(mode="json", exclude_none=True)
    pictures = [part for part in data["content"] if part["type"] == "image"]
    data["content"] = [part for part in data["content"] if part["type"] != "image"]
    if pictures:
        data["images"] = [{"mimeType": part["mimeType"]} for part in pictures]
    if not data.get("isError") and "structuredContent" not in data and len(data["content"]) == 1:
        part = data["content"][0]
        if part["type"] == "text":
            try:
                body = json.loads(part["text"])
            except (TypeError, ValueError):
                pass
            else:
                if isinstance(body, dict):
                    data["structuredContent"] = body
    return data, pictures


class OpenAIChat:
    def __init__(self, base_url, key, model, tools, system, prompt):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.model = model
        self.tools = [{"type": "function", "function": {"name": tool.name,
                      "description": tool.description, "parameters": tool.inputSchema}}
                      for tool in tools]
        self.messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]

    def request(self):
        return {"model": self.model, "messages": self.messages, "tools": self.tools, "tool_choice": "auto"}

    def response(self, data):
        message = data["choices"][0]["message"]
        self.messages.append(message)
        calls = []
        for item in message.get("tool_calls") or ():
            fn = item["function"]
            args = fn.get("arguments") or "{}"
            calls.append(Call(fn["name"], json.loads(args) if isinstance(args, str) else args, item["id"]))
        return message.get("content") or "", calls

    def add_results(self, results):
        for call, data, _ in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id,
                                  "content": json.dumps(data, ensure_ascii=False)})


class GeminiChat:
    def __init__(self, base_url, key, model, tools, system, prompt, screenshots=False):
        if not key:
            raise ValueError("Set GEMINI_API_KEY for Gemini")
        model = model.removeprefix("models/")
        self.url = base_url.rstrip("/") + f"/models/{quote(model, safe='')}:generateContent"
        self.headers = {"x-goog-api-key": key}
        self.system = system
        self.tools = [{"name": tool.name, "description": tool.description,
                       "parametersJsonSchema": tool.inputSchema} for tool in tools]
        self.contents = [{"role": "user", "parts": [{"text": prompt}]}]
        self.screenshots = screenshots

    def request(self):
        return {"systemInstruction": {"parts": [{"text": self.system}]},
                "contents": self.contents, "tools": [{"functionDeclarations": self.tools}]}

    def response(self, data):
        content = data["candidates"][0]["content"]
        self.contents.append(content)
        text = []
        calls = []
        for part in content["parts"]:
            if "text" in part and not part.get("thought"):
                text.append(part["text"])
            if "functionCall" in part:
                fn = part["functionCall"]
                calls.append(Call(fn["name"], fn.get("args", {}), fn.get("id")))
        return "\n".join(text), calls

    def add_results(self, results):
        parts = []
        images = []
        for call, data, pictures in results:
            reply = {"name": call.name, "response": {"result": data}}
            if call.id is not None:
                reply["id"] = call.id
            parts.append({"functionResponse": reply})
            if self.screenshots:
                images.extend({"inlineData": {"mimeType": pic["mimeType"], "data": pic["data"]}}
                              for pic in pictures)
        self.contents.append({"role": "user", "parts": parts + images})


def record(log, event, payload):
    if log:
        log.write(json.dumps({"time": datetime.now(timezone.utc).isoformat(),
                              "event": event, "payload": payload}, ensure_ascii=False) + "\n")
        log.flush()


async def run_agent(session, provider, *, base_url, key, model, prompt, max_steps, log, screenshots=False):
    if max_steps < 1:
        raise ValueError("max_steps must be positive")
    tools = (await session.list_tools()).tools
    reference = await session.call_tool("holyc_reference", {"topic": "all"})
    ref_data, _ = tool_record(reference)
    system = ("You operate a local isolated TempleOS VM via MCP. Use its tools to perform the user's "
              "task, verify the result in the guest, then summarize. HolyC quick reference:\n"
              + json.dumps(ref_data, ensure_ascii=False))
    if provider == "gemini":
        chat = GeminiChat(base_url, key, model, tools, system, prompt, screenshots)
    elif provider == "vllm":
        chat = OpenAIChat(base_url, key, model, tools, system, prompt)
    else:
        raise ValueError(f"Unknown provider: {provider}")
    allowed = {tool.name for tool in tools}
    use_proxy = urlsplit(chat.url).hostname not in {"localhost", "127.0.0.1", "::1"}
    async with httpx.AsyncClient(timeout=180, trust_env=use_proxy) as http:
        for _ in range(max_steps):
            request = chat.request()
            record(log, "model_request", request)
            response = await http.post(chat.url, headers=chat.headers, json=request)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError:
                record(log, "http_error", {"status": response.status_code, "body": response.text})
                raise
            payload = response.json()
            record(log, "model_response", payload)
            text, calls = chat.response(payload)
            if not calls:
                return text
            results = []
            for call in calls:
                if call.name in allowed and isinstance(call.args, dict):
                    result = await session.call_tool(call.name, call.args)
                    data, pictures = tool_record(result)
                else:
                    data, pictures = {"isError": True, "error": "Unknown tool or invalid argument object"}, []
                record(log, "tool_result", {"call": vars(call), "result": data, "images": pictures})
                results.append((call, data, pictures))
            chat.add_results(results)
    raise RuntimeError(f"Reached the {max_steps}-step model limit")


async def _main(args):
    base_url = args.base_url
    if args.provider == "gemini":
        base_url = base_url or "https://generativelanguage.googleapis.com/v1beta"
        model = args.model or "gemini-2.5-flash"
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise ValueError("Set GEMINI_API_KEY for Gemini")
    else:
        base_url = base_url or "http://127.0.0.1:8000/v1"
        model = args.model
        key = os.environ.get("OPENAI_API_KEY")
        if not model:
            raise ValueError("--model is required for vLLM")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    with args.log.open("a", encoding="utf-8") as log:
        async with start_session(args.state.resolve(), args.generation, args.session_disk) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                record(log, "session_start", {"provider": args.provider, "model": model})
                result = await run_agent(session, args.provider, base_url=base_url, key=key,
                                         model=model, prompt=args.prompt, max_steps=args.max_steps,
                                         log=log, screenshots=args.screenshots)
                record(log, "session_end", {"result": result})
    print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt")
    parser.add_argument("--provider", required=True, choices=("vllm", "gemini"))
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--state", default=ROOT / "state", type=Path)
    parser.add_argument("--generation")
    parser.add_argument("--session-disk", type=Path)
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--log", type=Path, default=ROOT / "state" / "agent-session.jsonl")
    parser.add_argument("--screenshots", action="store_true", help="Send returned PNGs to Gemini")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
