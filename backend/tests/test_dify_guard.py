"""Ask Agent 과부하 방지: 전체 시간 상한 / 답변 길이 상한을 넘으면 Dify 작업을 stop하고 DifyTimeout.
가짜 Dify(httpx.MockTransport)만 쓴다. 실제 Dify·Qwen 호출 없음.
실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_dify_guard -v
"""

import asyncio
import json
import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services import dify  # noqa: E402

AGENT = {"base_url": "http://dify.test/v1", "api_key": "app-test"}


def sse(obj: dict) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


class FakeDify:
    def __init__(self, stream):
        self.stream = stream  # async generator factory → bytes
        self.stopped: list[str] = []

    async def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/stop"):
            self.stopped.append(request.url.path.split("/")[-2])
            return httpx.Response(200, json={"result": "success"})
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=self.stream())


class GuardTest(unittest.TestCase):
    def setUp(self):
        self._orig = (dify._TRANSPORT, dify.ASK_AGENT_DEADLINE_SECONDS, dify.ASK_AGENT_MAX_ANSWER_CHARS)
        dify.ASK_AGENT_DEADLINE_SECONDS = 0.3
        dify.ASK_AGENT_MAX_ANSWER_CHARS = 50

    def tearDown(self):
        dify._TRANSPORT, dify.ASK_AGENT_DEADLINE_SECONDS, dify.ASK_AGENT_MAX_ANSWER_CHARS = self._orig

    def _chat(self, fake: FakeDify):
        dify._TRANSPORT = httpx.MockTransport(fake.handler)
        return asyncio.run(dify.chat(AGENT, "질문"))

    def test_endless_stream_is_cut_by_deadline_and_stopped(self):
        async def endless():
            yield sse({"event": "workflow_started", "task_id": "T1"})
            while True:  # Dify ping만 계속 오는 상황 (읽기 timeout이 걸리지 않음)
                await asyncio.sleep(0.05)
                yield sse({"event": "ping", "task_id": "T1"})

        fake = FakeDify(endless)
        with self.assertRaises(dify.DifyTimeout) as e:
            self._chat(fake)
        self.assertIn("초 안에 답하지 못해", str(e.exception))
        self.assertEqual(fake.stopped, ["T1"])

    def test_runaway_answer_is_cut_by_length(self):
        async def runaway():
            for _ in range(100):
                yield sse({"event": "message", "task_id": "T2", "answer": "반복 반복 반복 "})

        fake = FakeDify(runaway)
        with self.assertRaises(dify.DifyTimeout) as e:
            self._chat(fake)
        self.assertIn("자를 넘어", str(e.exception))
        self.assertEqual(fake.stopped, ["T2"])

    def test_normal_answer_passes(self):
        dify.ASK_AGENT_MAX_ANSWER_CHARS = 4000
        dify.ASK_AGENT_DEADLINE_SECONDS = 5

        async def normal():
            yield sse({"event": "node_finished", "task_id": "T3", "data": {"node_type": "knowledge-retrieval", "outputs": {"result": [
                {"content": "SQLite 결정", "metadata": {"document_name": "DEC-1.md", "score": 0.8}}]}}})
            yield sse({"event": "message", "task_id": "T3", "answer": "아직 재검토할 필요는 없습니다."})
            yield sse({"event": "workflow_finished", "task_id": "T3", "data": {"status": "succeeded", "outputs": {"answer": "아직 재검토할 필요는 없습니다."}}})

        fake = FakeDify(normal)
        result = self._chat(fake)
        self.assertEqual(result.answer, "아직 재검토할 필요는 없습니다.")
        self.assertEqual(fake.stopped, [])


if __name__ == "__main__":
    unittest.main()
