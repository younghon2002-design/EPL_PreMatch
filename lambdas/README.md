# lambdas

수집·적재·예측 Lambda 함수를 함수별 폴더로 둔다.

- 폴더 이름은 함수 이름을 snake_case로 쓴다 (예: `lambdas/collect_fpl/`)
- 언어는 Python이다
- DB 드라이버는 pg8000을 쓴다
- API 키는 환경변수 또는 Secrets Manager에서 읽고, 코드·커밋에 넣지 않는다
