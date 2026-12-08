"""Extraction 개선 회귀 테스트 (LLM 호출 없음: 결정적 코드 + 가짜 Stage 1 응답).

  1. 결정 아님 사후 검증 (브레인스토밍 / 질문형 제안 / 과거 결정 설명 / "오늘 결정 없음")
  2. 한국어 만·천 단위 숫자 (3만 명, 5천 명, 300만원, 2만 장) — 어림 표현은 숫자로 만들지 않음
  3. 현상 유지 / 미도입 결정
  4. 앞 발언 rationale 연결 (관련 없는 앞 발언은 연결하지 않음)
  5. metric alias (운영 API 서버 수 → server_count / 운영 부담 → MANUAL)
  6. 긴 원문 chunking (앞·중간·끝 결정 모두 추출, overlap 중복 병합)
  + Safety gate: 주관·미등록·비연결 조건은 CONNECTED가 되지 않는다

실행 (backend 폴더에서): .venv/bin/python -m unittest tests.test_extraction_improvements -v
"""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import metric_registry  # noqa: E402
from config import KNOWN_METRICS  # noqa: E402
from services import extraction  # noqa: E402
from services.decision_signals import COMMIT, classify_sentence  # noqa: E402
from services.korean_numbers import normalize_korean_number, parse_numbers  # noqa: E402
from services.review_trigger import normalize_review_trigger  # noqa: E402
from services.trigger_status import classify  # noqa: E402


def item(decision: str, evidence: list[str] | None = None, rationale: str = "", condition: str = "") -> dict:
    return {
        "topic": "general", "decision": decision, "rationale": rationale, "review_condition": condition,
        "evidence": evidence or [decision], "decision_status": "confirmed", "title": "", "assumptions": [],
    }


def run_stage1(content: str, respond) -> tuple[list[dict], list[str], dict, list[str]]:
    """_call_llm을 가짜로 바꿔 Stage 1만 실행. respond(받은 원문) → items. (항목, warnings, stats, 받은 원문 목록)"""
    seen: list[str] = []

    async def fake_call(llm, messages, schema, name, temperature):
        seen.append(messages[1]["content"])
        return {"items": respond(messages[1]["content"])}

    original = extraction._call_llm
    extraction._call_llm = fake_call
    try:
        llm = extraction.LLMRoute("local", "http://unused", "fake", client=None)
        kept, _dropped, warnings = asyncio.run(extraction._stage1(llm, content))
    finally:
        extraction._call_llm = original
    return kept, warnings, llm.stats, seen


def run_link(content: str, items: list[dict]) -> list[dict]:
    """rationale/조건 연결만 (결정적 코드)"""
    for it in items:
        it.setdefault("status", "confirmed")
    extraction._link_conditions(items, [], content, [])
    return items


class NoDecisionTest(unittest.TestCase):
    def test_brainstorm_is_not_a_decision(self):
        content = ("PM 아린: 오늘은 후보만 모으는 거니까요. 정리하면 문서 기반 챗봇, 문의 자동 분류 두 개가 나왔네요.\n"
                   "Data 소미: 네, 다음 회의에서 우선순위 정하죠.")
        line = "PM 아린: 오늘은 후보만 모으는 거니까요. 정리하면 문서 기반 챗봇, 문의 자동 분류 두 개가 나왔네요."
        kept, warnings, stats, _ = run_stage1(content, lambda _: [item("문서 기반 챗봇을 만듭니다.", [line])])
        self.assertEqual(kept, [])
        self.assertEqual(stats.get("non_decision_dropped"), 1)

    def test_question_proposal_is_not_a_decision(self):
        content = ("PM 다현: 그럼 Redis로 하나 더 띄우는 게 제일 무난하지 않을까요?\n"
                   "SRE 태오: 그것도 방법인데, 재고는 캐시 무효화가 문제예요.")
        q = "PM 다현: 그럼 Redis로 하나 더 띄우는 게 제일 무난하지 않을까요?"
        kept, *_ = run_stage1(content, lambda _: [item("Redis로 하나 더 띄우는 걸로 합시다.", [q])])
        self.assertEqual(kept, [])

    def test_question_followed_by_agreement_is_kept(self):
        content = "PM 다현: 그럼 캐시는 Redis로 하나 더 띄울까요?\nSRE 태오: 네, 그렇게 하죠."
        q = "PM 다현: 그럼 캐시는 Redis로 하나 더 띄울까요?"
        kept, *_ = run_stage1(content, lambda _: [item("캐시는 Redis로 하나 더 띄운다.", [q])])
        self.assertEqual(len(kept), 1)

    def test_past_decision_description_is_not_a_decision(self):
        line = "PM 소연: 푸시 알림은 지난 9월 회의에서 FCM 하나로 통일하기로 했었고, 지금 iOS도 FCM 경유로 보내고 있어요."
        kept, *_ = run_stage1(line, lambda _: [item("푸시 알림은 FCM 하나로 통일한다.", [line])])
        self.assertEqual(kept, [])

    def test_no_decision_sentinel(self):
        content = "PM 가람: 오늘은 결론 내지 말죠. 비용표 만들어 오시면 다음 주에 다시 봐요."
        kept, *_ = run_stage1(content, lambda _: [item("오늘 결정은 없습니다.", [content])])
        self.assertEqual(kept, [])

    def test_deferred_item_is_not_a_decision(self):
        line = "PM 수아: 온콜은 보상안 확인 후 다음 달 회의에서 다시 다룰게요."
        kept, *_ = run_stage1(line, lambda _: [item("온콜은 보상안 확인 후 다음 달 회의에서 다시 다룰게요.", [line])])
        self.assertEqual(kept, [])

    def test_keyword_alone_does_not_remove_real_decision(self):
        line = "PM 지현: Redis도 후보였지만 최종적으로는 도입하지 않기로 했습니다."
        kept, *_ = run_stage1(line, lambda _: [item("Redis도 후보였지만 최종적으로는 도입하지 않기로 했습니다.", [line])])
        self.assertEqual(len(kept), 1)

    def test_status_quo_and_non_adoption_are_decisions(self):
        for line in ("PM 지현: SQLite를 그대로 유지합니다.", "PM 지현: Redis는 이번 릴리스에서는 도입하지 않기로 했습니다.",
                     "SRE 하은: CI 러너는 지금처럼 자체 호스팅 GitLab Runner를 유지하겠습니다."):
            decision = line.split(": ", 1)[1]
            kept, *_ = run_stage1(line, lambda _, d=decision, ln=line: [item(d, [ln])])
            self.assertEqual(len(kept), 1, line)

    def test_status_description_has_no_commitment(self):
        self.assertIsNone(COMMIT.search("Redis를 아직 쓰고 있지 않습니다."))
        self.assertIsNotNone(COMMIT.search("Redis는 이번 릴리스에서는 도입하지 않기로 했습니다."))
        self.assertEqual(classify_sentence("지난 분기에 이미 없애기로 했던 거라, 410을 돌려주게 바꿔놨어요."), "past")


class KoreanNumberTest(unittest.TestCase):
    def test_values(self):
        cases = {"3만 명": 30000, "5천 명": 5000, "300만원": 3000000, "2만 장": 20000, "3천 건": 3000, "천 명": 1000,
                 "천오백 명": 1500, "1,000만원": 10000000, "5천만원": 50000000, "1만 5천 명": 15000, "2.5만": 25000,
                 "0.8초": 0.8, "800ms": 800, "99.9%": 99.9, "다섯 번": 5, "세 대": 3}
        for text, value in cases.items():
            self.assertEqual(normalize_korean_number(text), value, text)

    def test_vague_or_non_numbers_are_not_guessed(self):
        for text in ("수만 명쯤", "몇천 명 이상", "상당히 많은 사용자", "만약", "천천히", "백업", "이상", "사만다"):
            self.assertIsNone(normalize_korean_number(text), text)
        self.assertEqual(parse_numbers("오늘은 이만 하죠"), [])

    def test_no_overlapping_spans(self):
        self.assertEqual([s.value for s in parse_numbers("가입자가 3만 명을 넘으면")], [30000])

    def test_trigger_validation_accepts_korean_magnitudes(self):
        cond = "가입 사용자 수가 3만 명 이상이 되면 replica 다시 검토하는 걸로요"
        for threshold, unit in ((30000, "명"), (3, "만 명")):
            t, problems, _ = extraction.validate_trigger(
                {"type": "metric", "raw_metric": "가입 사용자 수", "operator": ">=", "threshold": threshold, "unit": unit},
                cond, KNOWN_METRICS)
            self.assertEqual(problems, [])
            self.assertEqual((t["threshold"], t["metric_key"]), (30000, "user_count"))
        t, problems, _ = extraction.validate_trigger(
            {"type": "metric", "raw_metric": "월 LLM API 비용", "operator": ">", "threshold": 300, "unit": "만원"},
            "월 LLM API 비용이 300만원을 넘으면 다시 검토합니다", KNOWN_METRICS)
        self.assertEqual((problems, t["threshold"], t["unit"]), ([], 3000000, "원"))
        t, problems, _ = extraction.validate_trigger(
            {"type": "metric", "raw_metric": "하루 생성 이미지 수", "operator": ">", "threshold": 20000, "unit": "장"},
            "하루 생성 이미지가 2만 장을 넘으면 다시 보죠", KNOWN_METRICS)
        self.assertEqual(problems, [])

    def test_vague_threshold_is_rejected(self):
        _, problems, _ = extraction.validate_trigger(
            {"type": "metric", "raw_metric": "사용자 수", "operator": ">", "threshold": 30000, "unit": "명"},
            "수만 명쯤 되면 다시 보죠", KNOWN_METRICS)
        self.assertTrue(problems)


class RationaleTest(unittest.TestCase):
    def test_previous_utterance_with_consequence_connective(self):
        content = "SRE 하은: 피크 CPU가 40% 수준이에요. 아직 여유가 있어요.\nPM 지현: 그럼 서버 증설은 하지 않고 현재 구성으로 유지하죠."
        [it] = run_link(content, [item("서버 증설은 하지 않고 현재 구성으로 유지하죠.")])
        self.assertEqual(it["rationale"], "피크 CPU가 40% 수준이에요. 아직 여유가 있어요.")

    def test_previous_reason_marker(self):
        content = "Backend 준서: 지금 커넥션이 120개 정도라서 풀러 없이도 버텨요.\nPM 나래: PgBouncer는 도입하지 않겠습니다."
        [it] = run_link(content, [item("PgBouncer는 도입하지 않겠습니다.")])
        self.assertEqual(it["rationale"], "지금 커넥션이 120개 정도라서 풀러 없이도 버텨요.")

    def test_unrelated_previous_utterance_is_not_linked(self):
        for content in (
            "Frontend 유진: 점심 뭐 먹을까요?\nPM 지현: 그럼 서버 증설은 하지 않겠습니다.",  # 질문
            "Data 소미: 대시보드는 다음 주에 공유드릴게요.\nPM 지현: 서버 증설은 하지 않겠습니다.",  # 접속 표현·이유 표현 없음
            "PM 지현: 로그는 Loki로 가죠.\nPM 지현: 그럼 서버 증설은 하지 않겠습니다.",  # 앞 발언도 결정
        ):
            [it] = run_link(content, [item("서버 증설은 하지 않겠습니다.")])
            self.assertEqual(it["rationale"], "", content)


class AliasSafetyTest(unittest.TestCase):
    def test_deterministic_aliases(self):
        cases = [("운영 API 서버 수", "대", "server_count"), ("가입 사용자 수", "명", "user_count"),
                 ("일주일에 프로덕션 배포 횟수", "회", "deployment_count"), ("하루 로그 발생량", "GB", "daily_log_volume_gb"),
                 ("하루 배치 작업 실패 건수", "건", "failed_job_count")]
        for raw, unit, expected in cases:
            self.assertEqual(metric_registry.canonicalize(raw, unit), expected, raw)

    def test_different_concepts_are_not_merged(self):
        for raw in ("활성 사용자 수", "유료 사용자 수", "하루 사용자 수", "동시 사용자 수", "하루 실패 건수", "주간 결제 실패 건수",
                    "운영 부담", "인프라 부담", "월간 로그 발생량"):
            self.assertIsNone(metric_registry.canonicalize(raw), raw)

    def test_safety_gate_never_connects_non_auto_conditions(self):
        """주관 → MANUAL, 미등록 → NEEDS_MAPPING, 비연결 registry 지표 → NEEDS_MAPPING (CONNECTED 아님)"""
        cases = [
            ({"type": "metric", "raw_metric": "운영 부담", "operator": ">", "threshold": 3, "unit": "회"}, "운영 부담이 3회 넘게 커지면 다시 보죠", "MANUAL"),
            ({"type": "metric", "raw_metric": "고객 불만 건수", "operator": ">", "threshold": 10, "unit": "건"}, "고객 불만이 10건을 넘으면 다시 검토", "MANUAL"),
            ({"type": "metric", "raw_metric": "활성 사용자 수", "operator": ">", "threshold": 5000, "unit": "명"}, "활성 사용자 수가 5천 명을 넘으면 다시 보죠", "NEEDS_MAPPING"),
            ({"type": "metric", "raw_metric": "하루 실패 건수", "operator": ">", "threshold": 5, "unit": "건"}, "하루 실패 건수가 5건을 넘으면 다시 검토", "NEEDS_MAPPING"),
            ({"type": "metric", "raw_metric": "주간 배포 횟수", "operator": ">", "threshold": 5, "unit": "회"}, "주간 배포 횟수가 5회를 넘으면 다시 검토", "NEEDS_MAPPING"),
        ]
        for raw, cond, expected in cases:
            t, problems, _ = extraction.validate_trigger(raw, cond, KNOWN_METRICS)
            self.assertEqual(problems, [], cond)
            self.assertEqual(classify(normalize_review_trigger(t)).mapping_status, expected, cond)


class LongDocumentTest(unittest.TestCase):
    DECISIONS = ["캐시는 인메모리 LRU로 가기로 했습니다.", "CI 러너는 지금처럼 자체 호스팅으로 유지하겠습니다.",
                 "금요일 오후 배포 금지는 그대로 유지합니다."]

    def _doc(self) -> str:
        filler = [f"Backend 민준: 참고로 지난주 버그 {i}건은 재현 중이에요. 로그 보고 원인 정리해서 공유드릴게요." for i in range(1, 120)]
        lines = ["# 주간 엔지니어링 회의", f"PM 지현: {self.DECISIONS[0]}", *filler[:60], f"SRE 하은: {self.DECISIONS[1]}",
                 *filler[60:], f"PM 지현: {self.DECISIONS[2]}"]
        return "\n".join(lines)

    def test_front_middle_end_decisions_all_extracted_and_deduplicated(self):
        doc = self._doc()
        self.assertGreater(len(doc), extraction.CHUNK_THRESHOLD)

        def respond(text):  # 가짜 모델: 받은 원문(chunk) 안에 있는 결정만 돌려준다
            return [item(d, [d]) for d in self.DECISIONS if d in text]

        kept, _warnings, stats, seen = run_stage1(doc, respond)
        self.assertGreater(len(seen), 1)  # chunk마다 호출
        self.assertEqual(stats.get("chunks"), len(seen))
        self.assertEqual(sorted(k["decision"] for k in kept), sorted(self.DECISIONS))  # 중복 없이 3개

    def test_overlap_duplicates_are_merged(self):
        doc = self._doc()

        def respond(_text):  # 모든 chunk가 같은 결정을 돌려줘도 하나로 합친다
            return [item(self.DECISIONS[0], [self.DECISIONS[0]])]

        kept, *_ = run_stage1(doc, respond)
        self.assertEqual(len(kept), 1)

    def test_short_document_is_not_chunked(self):
        _kept, _w, stats, seen = run_stage1("PM 지현: 캐시는 인메모리 LRU로 가기로 했습니다.", lambda _: [])
        self.assertEqual((len(seen), stats.get("chunks")), (1, None))


if __name__ == "__main__":
    unittest.main()


class GroundingTest(unittest.TestCase):
    """원문에 근거가 하나도 없는 후보는 만들지 않는다 (작은 모델이 프롬프트 예시를 그대로 내놓는 경우)"""

    def _extract(self, content: str, items: list[dict]):
        async def fake_call(llm, messages, schema, name, temperature):
            if name == "decision_line":
                return {"line": 0}  # 원문에 결정 줄 없음
            return {"items": items}

        original = extraction._call_llm
        extraction._call_llm = fake_call
        try:
            return asyncio.run(extraction.extract(content, KNOWN_METRICS, provider="local"))
        finally:
            extraction._call_llm = original

    def test_hallucinated_example_is_not_a_candidate(self):
        content = "숨트립 개요\n서비스명: 숨트립\n한국관광공사 API로 숨은 여행지를 랜덤 추천한다."
        hallucinated = item("MVP에서는 Kafka를 도입하지 않는다.", ["MVP에서는 Kafka를 도입하지 않는다."],
                            condition="트래픽이 10,000 이상 발생하면 Kafka 도입을 다시 검토한다.")
        drafts, warnings = self._extract(content, [hallucinated])
        self.assertEqual(drafts, [])
        self.assertTrue(any("candidate skipped" in w for w in warnings))

    def test_grounded_decision_is_kept(self):
        line = "PM 지현: 캐시는 인메모리 LRU로 가기로 했습니다."
        drafts, _ = self._extract(line, [item("캐시는 인메모리 LRU로 가기로 했습니다.", [line])])
        self.assertEqual(len(drafts), 1)


class ProvisionalDecisionTest(unittest.TestCase):
    """개발 문서의 '지금은 임시값/보류 + 추후 교체'를 잠정 결정으로 잡는다 (LLM 호출 없음, 원문 그대로)"""

    DOC = "\n".join([
        "## 7단계: 스코어링",
        "  지표 | 가중치 | 상태",
        "  테마 매칭도 | 45% | 정상 반영",
        "  혼잡도(관광 수요 강도) | 15% | 미연동, 중립값(50점) 고정",
        "  예산 매칭도 | 10% | 미연동, 중립값(50점) 고정",
        "## 아직 미완성/추후 보강",
        "- 관광 수요 강도 API 연동 → 혼잡도 지표 실제 데이터로 교체 필요",
        "- 예산 매칭 — TourAPI에 가격 정보가 부족해 근사치 방식 검토 필요",
        "- 지역(area_code) — 현재 호출 1회당 지역 1곳 랜덤 선택, 여러 지역을 섞는 방식은 API 호출량 문제로 보류. 추후 사용자가 직접 지역을 선택하는 화면과 연결 필요",
    ])

    def _find(self, content: str, items: list[dict] | None = None) -> list[dict]:
        return extraction._provisional_items(extraction._units(content), items or [], [])

    def test_scoring_doc_yields_three_grounded_decisions(self):
        found = {it["decision"]: it for it in self._find(self.DOC)}
        self.assertEqual(len(found), 3)
        crowd = found["혼잡도(관광 수요 강도) | 15% | 미연동, 중립값(50점) 고정"]
        self.assertEqual(crowd["review_condition"], "관광 수요 강도 API 연동 → 혼잡도 지표 실제 데이터로 교체 필요")
        budget = found["예산 매칭도 | 10% | 미연동, 중립값(50점) 고정"]
        self.assertIn("근사치 방식 검토 필요", budget["review_condition"])
        region = found["지역(area_code) — 현재 호출 1회당 지역 1곳 랜덤 선택, 여러 지역을 섞는 방식은 API 호출량 문제로 보류"]
        self.assertEqual(region["review_condition"], "추후 사용자가 직접 지역을 선택하는 화면과 연결 필요")
        self.assertEqual(region["rationale"], "여러 지역을 섞는 방식은 API 호출량 문제로 보류")
        for it in found.values():
            self.assertEqual(it["preset_trigger"]["type"], "manual")
            for text in [it["decision"], it["review_condition"], it["rationale"], *it["evidence"]]:
                if text:
                    self.assertTrue(extraction.evidence_in_source(text, self.DOC), text)

    def test_todo_alone_is_not_a_decision(self):
        content = "## 추후 보강\n- 관광 수요 강도 API 연동 → 혼잡도 지표 실제 데이터로 교체 필요\n- 로그인 화면 디자인 검토 필요"
        self.assertEqual(self._find(content), [])

    def test_status_without_followup_is_not_a_decision(self):
        content = "  혼잡도 | 15% | 미연동, 중립값(50점) 고정\n  예산 매칭도 | 10% | 정상 반영"
        self.assertEqual(self._find(content), [])

    def test_ambiguous_pairing_is_skipped(self):
        content = "\n".join([
            "  혼잡도 지표 | 15% | 미연동, 중립값(50점) 고정",
            "  예산 지표 | 10% | 미연동, 중립값(50점) 고정",
            "## 추후 보강",
            "- 지표 데이터 교체 필요",  # 두 상태 줄 모두와 맞음 → 어느 결정의 조건인지 모름
        ])
        self.assertEqual(self._find(content), [])

    def test_existing_llm_item_is_not_duplicated(self):
        line = "- 지역(area_code) — 현재 호출 1회당 지역 1곳 랜덤 선택, 여러 지역을 섞는 방식은 API 호출량 문제로 보류. 추후 사용자가 직접 지역을 선택하는 화면과 연결 필요"
        existing = [item("현재 호출 1회당 지역 1곳 랜덤 선택", [line])]
        self.assertEqual(self._find(line, existing), [])

    def test_extract_adds_provisional_with_manual_trigger_without_stage2(self):
        calls: list[str] = []

        async def fake_call(llm, messages, schema, name, temperature):
            calls.append(name)
            if name == "decision_line":
                return {"line": 0}
            return {"items": []}

        original = extraction._call_llm
        extraction._call_llm = fake_call
        try:
            drafts, warnings = asyncio.run(extraction.extract(self.DOC, KNOWN_METRICS, provider="local"))
        finally:
            extraction._call_llm = original
        self.assertEqual(len(drafts), 3)
        self.assertTrue(all(d["review_trigger"]["type"] == "manual" and d["evidence_in_source"] for d in drafts))
        self.assertNotIn("review_trigger", calls)  # 조건은 원문 그대로 manual (모델 구조화 없음)
        self.assertEqual(sum(extraction.PROVISIONAL_WARNING in w for w in warnings), 3)
