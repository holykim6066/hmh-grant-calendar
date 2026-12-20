# 로봇·R&D 공고 캘린더

매일 10:00(KST) GitHub Actions가 `collect.py`로 공고를 수집해 `site/data.json`을 갱신하고 GitHub Pages에 배포합니다.

- 수집 범위: 로봇 + 경기·안산 지역 + R&D 공고 (기업마당, IRIS, SMTECH, 한국로봇산업진흥원)
- 마감 후 90일 지난 공고는 자동 삭제
- 기업마당은 공공데이터포털 API 키 필요: Settings → Secrets and variables → Actions → `DATA_GO_KR_KEY`
- 수동 실행: Actions 탭 → "공고 캘린더 갱신" → Run workflow
