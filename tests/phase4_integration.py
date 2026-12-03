"""End-to-end MCP and provider schema checks on genuine isolated QEMU guests."""

import asyncio
from base64 import b64decode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
from threading import Thread
import traceback
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp import ClientSession
from PIL import Image

from templeharness import ROOT
from templeharness.agent_bridge import run_agent, start_session
from templeharness.journal import Journal


def object_result(result):
    assert not result.isError, result
    return result.structuredContent or json.loads(result.content[0].text)


class SchemaEndpoint(BaseHTTPRequestHandler):
    calls: list[tuple[str, dict]] = []
    errors: list[Exception] = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        try:
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.calls.append((self.path, payload))
            if self.path == "/v1/chat/completions":
                reply = self.vllm(payload)
            else:
                assert self.path == "/v1beta/models/gemini-2.5-flash:generateContent"
                reply = self.gemini(payload)
            raw = json.dumps(reply).encode()
            self.send_response(200)
        except Exception as exc:
            self.errors.append(exc)
            traceback.print_exc()
            raw = json.dumps({"error": repr(exc)}).encode()
            self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def vllm(self, payload):
        assert payload["model"] == "schema-test"
        messages = payload["messages"]
        assert "HolyC quick reference" in messages[0]["content"]
        assert {item["function"]["name"] for item in payload["tools"]} >= {"exec_holyc", "capture_screen"}
        message: dict[str, Any] = {"role": "assistant", "content": None}
        if messages[-1]["role"] == "user":
            message["tool_calls"] = [{"id": "call-real-qemu", "type": "function", "function": {
                "name": "exec_holyc", "arguments": json.dumps({"code": '"VLLM=%d\\n",7*8;'})}}]
        else:
            assert messages[-1]["tool_call_id"] == "call-real-qemu"
            assert json.loads(messages[-1]["content"])["structuredContent"]["output"] == "VLLM=56\n"
            message["content"] = "vLLM schema and real JIT passed"
        return {"choices": [{"message": message}]}

    def gemini(self, payload):
        assert self.headers.get("x-goog-api-key") == "test-key"
        assert "HolyC quick reference" in payload["systemInstruction"]["parts"][0]["text"]
        assert "exec_holyc" in {f["name"] for f in payload["tools"][0]["functionDeclarations"]}
        contents = payload["contents"]
        if len(contents) == 1:
            parts = [
                {"functionCall": {"name": "exec_holyc", "args": {"code": '"GEMINI=%d\\n",8*9;'},
                                  "id": "real-jit"}, "thoughtSignature": "opaque-schema-test"},
                {"functionCall": {"name": "capture_screen", "args": {}, "id": "real-vga"}},
            ]
        else:
            assert contents[-2]["parts"][0]["thoughtSignature"] == "opaque-schema-test"
            results = contents[-1]["parts"]
            response = results[0]["functionResponse"]
            assert response["id"] == "real-jit"
            assert response["response"]["result"]["structuredContent"]["output"] == "GEMINI=72\n"
            assert results[1]["functionResponse"]["id"] == "real-vga"
            img = results[2]["inlineData"]
            assert img["mimeType"] == "image/png"
            assert Image.open(io.BytesIO(b64decode(img["data"]))).size == (640, 480)
            parts = [{"text": "Gemini schema, real JIT and image passed"}]
        return {"candidates": [{"content": {"role": "model", "parts": parts}}]}


def screenshot(session_result, journal, slug, title, note):
    assert not session_result.isError, session_result
    picture = next(part for part in session_result.content if part.type == "image")
    raw = b64decode(picture.data)
    with Image.open(io.BytesIO(raw)) as image:
        assert image.size == (640, 480)
        image.verify()
    latest = max(int(p.name.split("_")[0]) for p in journal.screens.glob("[0-9]*_*.png"))
    path = journal.screens / f"{latest+1:03d}_{slug}.png"
    path.write_bytes(raw)
    journal.note(title, note, path)


async def mcp_check(session, gen, journal):
    available = {tool.name for tool in (await session.list_tools()).tools}
    assert len(available) == 13
    status = object_result(await session.call_tool("vm_status"))
    dump = object_result(await session.call_tool("state_dump"))
    assert status["running"] and dump["generation"] == gen
    value = object_result(await session.call_tool("exec_holyc", {"code": 'I64 proof=42;"MCP=%d\\n",proof;'}))
    assert value == {"status": "OK", "output": "MCP=42\n"}
    assert object_result(await session.call_tool("tool_call", {"name": "SYS.CACHE"}))["result"] == 8388608
    saved = object_result(await session.call_tool("snapshot_save", {"name": "mcp_proof"}))
    assert saved == {"saved": "mcp_proof"}
    await session.call_tool("exec_holyc", {"code": "proof=7;"})
    result = object_result(await session.call_tool("snapshot_restore", {"name": "mcp_proof"}))
    assert result == {"restored": "mcp_proof"}
    restored = object_result(await session.call_tool("exec_holyc", {"code": '"RESTORE=%d\\n",proof;'}))
    assert restored["output"] == "RESTORE=42\n"
    assert object_result(await session.call_tool("arena_info"))["capacity_bytes"] == 16 * 1024**2
    registered = object_result(await session.call_tool("tool_register", {
        "name": "MCP_PROOF", "code": "I64 ToolMain(){return 42;}"}))
    assert registered["registered"] == "MCP_PROOF"
    assert "MCP_PROOF" in object_result(await session.call_tool("tool_list"))["result"]
    assert object_result(await session.call_tool("tool_call", {"name": "MCP_PROOF"}))["result"] == 42
    assert object_result(await session.call_tool("tool_remove", {"name": "MCP_PROOF"}))["removed"] == "MCP_PROOF"
    if gen == "gen_010":
        args = {"prompt": "Once upon a time", "max_tokens": 8}
        generated = object_result(await session.call_tool("tool_call", {"name": "llm_generate", "args": args}))
        assert generated["tokens"] == [432, 383, 286, 261, 376, 298, 315, 421]
        sampled = object_result(await session.call_tool("tool_call", {
            "name": "LLM_GENERATE", "args": {"prompt": "Once upon a time", "max_tokens": 4, "temperature": 0.7}}))
        assert 1 <= sampled["count"] <= 4 and all(0 <= token < 512 for token in sampled["tokens"])
        object_result(await session.call_tool("tool_register", {
            "name": "MCP_ARGS", "code": "I64 ToolMain(){return th_tool_arg_size;}"}))
        result = object_result(await session.call_tool("tool_call", {"name": "MCP_ARGS", "args": {"n": 7}}))
        assert result["result"] == 8
        await session.call_tool("tool_remove", {"name": "MCP_ARGS"})
    image = await session.call_tool("capture_screen", {"diff_with_last": True})
    second_image = await session.call_tool("capture_screen", {"diff_with_last": True})
    assert 0 <= json.loads(second_image.content[0].text)["changed_pixel_ratio"] <= 1
    screenshot(image, journal, f"{gen}_mcp", f"{gen} · MCP stdio",
               f"PID {status['pid']}. MCP initialize ve 13 araç keşfi. STATE_DUMP, EXEC, "
               "SYS.CACHE, arena ve QMP snapshot dönüşü doğrulandı. VGA PNG gerçek MCP yanıtından.")


async def verify(state):
    journal = Journal(ROOT)
    for gen in ("gen_009", "gen_010"):
        async with start_session(state, gen) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await mcp_check(session, gen, journal)
                if gen != "gen_010":
                    continue
                with ThreadingHTTPServer(("127.0.0.1", 0), SchemaEndpoint) as server:
                    thread = Thread(target=server.serve_forever)
                    thread.start()
                    try:
                        uri = f"http://127.0.0.1:{server.server_port}"
                        log = io.StringIO()
                        common = {"prompt": "Run the real guest and check the result", "max_steps": 3, "log": log}
                        assert await run_agent(session, "vllm", base_url=uri + "/v1", key=None,
                                               model="schema-test", **common) == "vLLM schema and real JIT passed"
                        assert await run_agent(session, "gemini", base_url=uri + "/v1beta", key="test-key",
                                               model="gemini-2.5-flash", screenshots=True,
                                               **common) == "Gemini schema, real JIT and image passed"
                        assert len(SchemaEndpoint.calls) == 4 and not SchemaEndpoint.errors
                        assert sum(json.loads(line)["event"] == "tool_result" for line in log.getvalue().splitlines()) == 3
                    finally:
                        server.shutdown()
                        thread.join()
                image = await session.call_tool("capture_screen")
                screenshot(image, journal, "gen_010_agent_bridge", "vLLM / Gemini · Sağlayıcı şemaları",
                           "Her adaptör iki yerel HTTP turu tamamladı. vLLM, COM1 JIT ile 56 ve Gemini 72 aldı. "
                           "Gemini oturumuna gerçek QEMU 640×480 PNG’si taşındı. HTTP cevapları test sunucusundan, "
                           "araç sonuçlarının tamamı gerçek MCP ve QEMU oturumundan.")


if __name__ == "__main__":
    asyncio.run(verify((Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "state").resolve()))
