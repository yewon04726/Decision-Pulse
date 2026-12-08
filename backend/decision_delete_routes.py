"""결정 삭제 API (app.py에 include_router로 연결). 설명은 services/decision_delete.py 참고."""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from services import decision_delete

router = APIRouter()


class DecisionDeleteResponse(BaseModel):
    decision_id: str
    removed: dict[str, int]  # 표별로 지운 행 수
    knowledge: dict[str, str]  # gbrain / dify: deleted | none | disabled | not_connected | failed: …


@router.delete("/api/decisions/{decision_id}", response_model=DecisionDeleteResponse)
async def delete_decision(decision_id: str, project_id: int = Query(...)):
    try:
        result = await decision_delete.delete_decision(project_id, decision_id)
    except decision_delete.DecisionDeleteError as e:
        raise HTTPException(e.status, str(e))
    return DecisionDeleteResponse(decision_id=result.decision_id, removed=result.removed, knowledge=result.knowledge)
