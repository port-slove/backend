# 프론트 Webpack 스타일 복구 준비

- Rocky Linux 8에서 Turbopack 네이티브 의존성 실패로 Webpack을 사용하던 빌드에서 Tailwind 클래스가 생성되지 않은 문제를 확인했다. 원본을 유지한 별도 빌드에 PostCSS 플러그인을 추가하고, 스타일 확인 후에만 systemd 실행 경로를 전환하는 `scripts/deploy/frontend-style-fix.sh`를 준비했다.
- 스크립트는 빌드·스타일 검증 실패 시 기존 실행 서비스에 영향을 주지 않으며, 전환 후 상태 확인이 실패하면 systemd 설정을 복원한다. 원본 프론트 Git 저장소 수정과 동기화는 별도로 필요하다.
- 검증: `bash -n` 셸 문법 검사. 실제 서버 실행, Rocky Linux 네이티브 의존성 호환성과 시각 확인은 아직 하지 않았다. 백엔드 API·DB·ERD는 변경하지 않았다.
