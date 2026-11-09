---
name: popo-review
description: POPO의 코드 변경, 시뮬레이션 회귀, ETA·선석·권고 계산을 독립 검토할 때 사용하는 워크플로.
---

기능명세서와 실제 diff를 확인하고 `docs/harness/WORKFLOW.md`의 **코드 리뷰** 절차를 수행한다.
특히 `docs/engineering/invariants.md`의 출처·항로·신뢰도·시간·단위 불변조건을 확인한다.
수정 범위를 넓히지 말고, 실제 재현 근거가 있는 발견 사항을 중요도 순서로 보고한다.
