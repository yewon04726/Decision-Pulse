"""결정이 아닌 문장 판별 (결정적 코드, LLM 없음). Stage 1 후보를 사후 검증할 때 쓴다 (services/extraction.py).

후보의 '근거 문장'(원문에 있는 결정 문장 / 재검토 조건이 아닌 evidence 줄)이 모두 아래 중 하나이고,
어느 문장에도 '지금 합의/확정' 표현이 없을 때만 후보를 버린다. 키워드 하나로 실제 결정을 지우지 않기 위해:
  - 근거 문장 하나라도 결정 신호가 없으면 → 유지 (판단 보류)
  - 근거 문장 하나라도 현재 합의 표현이 있으면 → 유지
    예) "Redis도 후보였지만 최종적으로 도입하지 않기로 했습니다." → '최종', '않기로' → 결정

  sentinel  : 결정 없음 선언 / 명시적 미결정   ("오늘 결정은 없습니다", "결론 내지 말죠", "올릴지 말지")
  question  : 질문형 제안 (바로 다음 1–2 발언이 동의가 아니면)   ("~하지 않을까요?", "~로 할까요?")
  past      : 과거 결정·사실 설명   ("지난 9월 회의에서 FCM으로 통일하기로 했었고")
  deferred  : 다음으로 미룸   ("다음 달 회의에서 다시 다룰게요", "결과 나오면 그때 후보를 좁혀보죠")
  candidate : 후보·아이디어 나열   ("네 개가 나왔네요", "후보만 모으는 거니까요")
"""

from __future__ import annotations

import re

SENTINEL = re.compile(
    r"결정(?:은|이|사항은|된\s*건)?\s*(?:없|아직)|결론(?:은|을|이)?\s*(?:없|안\s*났|내지\s*(?:말|맙|않)|내기\s*어렵|못\s*냈)"
    r"|(?:오늘은|아직|당장은)\s*(?:안|못)\s*정하|(?<![가-힣])정하지\s*(?:말|맙|않)|(?:결정|확정)(?:을|은|는)?\s*(?:하지\s*(?:않|말|맙)|안\s*(?:하|했)|미루|보류)"
    r"|지\s*말지|아직\s*(?:결정|확정)(?:되지|하지|\s*안|\s*못)"
)
QUESTION_END = re.compile(r"(?:\?|(?<!니)까요|을까|할까|나요|어때요|어떨까|않을까|없을까|건가요|맞나요)\s*[?.!~]*\s*$")
AGREE = re.compile(r"^(?:네|예|좋아요|좋습니다|동의|그렇게\s*하죠|그걸로|그럼\s*그걸로|오케이|OK|ㅇㅋ)")
PAST_TIME = re.compile(r"지난\s*(?:주|달|분기|회의|번|해|\d+\s*월|스프린트|목요일|금요일|월요일|화요일|수요일)|이전에|예전에|작년|지난번|이미")
PAST_VERB = re.compile(r"(?:었|았|였|했|됐|났|갔|왔|놨|웠)(?:고|어요|습니다|는데|다|죠|지만|으니|던|었)")
DEFER = re.compile(
    r"다음\s*(?:주|달|번|회의|스프린트|미팅|분기)\S*\s*(?:\S+\s*){0,4}?(?:다시\s*)?(?:다루|다룰|정하|정할|정해|결정|논의|얘기|이야기|보|봐|봅)\S*"
    r"|(?:받아\s*보고|보고\s*나서|나오면|확인\s*후|결과(?:를)?\s*(?:보고|바탕으로))\s*(?:\S+\s*){0,4}?(?:다시|그때|정하|정할|결정|좁혀|논의|다루|다룰)\S*"
)
CANDIDATE = re.compile(r"후보(?:만|를|로|는|가|안)?|아이디어|브레인스토밍|나왔네요|모아\s*보|해\s*볼\s*수|할\s*수도\s*있|생각해\s*볼")
# 지금 이 회의에서 합의/확정했다는 표현 (과거형 '했었/했던'은 제외)
COMMIT = re.compile(
    r"하겠습니다|하겠어요|하겠고|합시다|(?<!얘기)(?<!이야기)하죠|로\s*가(?:죠|요|고|겠)|갑시다|갑니다|걸로|"
    r"기로\s*(?:했습니다|해요|하죠|합시다|결정|합의|정했)|확정|최종|유지(?:합니다|하겠|하죠|하고|할게요|해요)|"
    r"않겠습니다|않기로|안\s*하기로|않는\s*걸로|두겠습니다|둡니다|씁니다|쓰겠습니다|적용합니다|정하죠|정합시다"
)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def classify_sentence(sentence: str, following: list[str] | None = None) -> str | None:
    """문장 하나의 '결정 아님' 사유. 결정 신호가 없거나 현재 합의 표현이 있으면 None."""
    s = sentence.strip()
    if SENTINEL.search(s):
        return "sentinel"
    if QUESTION_END.search(s):
        agreed = any(AGREE.match(re.sub(r"^[^:]{1,14}:\s*", "", f.strip())) for f in (following or [])[:2])
        return None if agreed else "question"
    rest = DEFER.sub(" ", s)
    if COMMIT.search(rest):
        return None
    if rest != s:
        return "deferred"
    if PAST_TIME.search(s) and PAST_VERB.search(s):
        return "past"
    if CANDIDATE.search(s):
        return "candidate"
    return None


def non_decision_reason(sentences: list[tuple[str, list[str]]]) -> str | None:
    """근거 문장 목록 [(문장, 다음 발언들)] → 모두 '결정 아님'이면 사유, 아니면 None.
    문장이 없으면 판단하지 않는다 (None)."""
    if not sentences:
        return None
    reasons = [classify_sentence(s, nxt) for s, nxt in sentences]
    if any(r is None for r in reasons):
        return None
    return reasons[0]
