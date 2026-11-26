# news 픽스처

collect-news 테스트용 RSS. 11-03 로컬 샘플(`data/samples/rss/`, 커밋 안 함)의 **구조만** 따라 만든 합성 피드다.
제목·요약문은 지어낸 문장이고 언론사 문장은 넣지 않는다. 기준 시각은 테스트의 NOW(2026-11-25 12:00 UTC).

| 파일 | 따라 한 구조 | 들어 있는 경우 |
| --- | --- | --- |
| `bbc_pl.xml` | BBC 프리미어리그 피드 (CDATA, `?at_medium=RSS` 링크, `#0` guid, media:thumbnail: 첫 기사는 BBC 이미지 호스트 모양의 지어낸 주소, 11-26 썸네일) | 두 팀 기사, 여자 팀 기사, 팀 없는 기사, 5팀 기사, 라이브, 오래된 기사, 발행 시각 없음 |
| `sky_pl.xml` | Sky 11661 (xml-stylesheet, enclosure, `<em>`이 든 요약문, guid 없음) | 기사, 라이브 블로그, 영상, 경기 페이지, 요약문 없는 기사, 미래 시각 |
| `sky_arsenal.xml` | Sky 구단 피드 (구역 번호만 다른 같은 기사) | sky_pl과 같은 기사(요약문 없음), 구단 기사 |
| `athletic_arsenal.xml`, `athletic_chelsea.xml` | Athletic 구단 피드 | 두 피드에 같은 기사, 라이브 블로그 |
| `doctype.xml`, `broken.xml` | 잘못된 피드 | DOCTYPE·ENTITY, 닫히지 않은 XML |
