---
name: popo-feature
description: POPO 기능명세서 항목을 실제 구현 코드에 연결해 작은 단위로 개발하고 테스트할 때 사용하는 워크플로.
---

POPO 기능 구현에서는 먼저 `AGENTS.md`, 해당 명세서 행과 관련 기존 코드만 읽는다.
`docs/harness/WORKFLOW.md`의 **기능 구현** 절차를 수행한다.
도메인 계산·시뮬레이션·지도 연동 작업이면 `docs/engineering/invariants.md`를 추가로 확인한다.
요구사항이 비어 있거나 MVP 승인 전이면 먼저 경계와 수용 기준을 제시하고 확정 동작을 임의로 만들지 않는다.
