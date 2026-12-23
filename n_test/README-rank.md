# 네이버 메인 테스트

`start_rank.cmd`를 더블클릭한 뒤 PC 또는 모바일을 선택하고 **시작**을 누르면 해당 네이버 메인 페이지가 열린다. **중지**를 누르거나 Chrome 창을 닫으면 실행이 끝난다.

기존 `n_rank/.venv`가 있으면 그대로 사용할 수 있다. 독립 실행 환경을 만들려면 `setup_rank.cmd`를 실행한다. 로그인 정보는 필요 없다.

```powershell
..\n_rank\.venv\Scripts\python.exe .\rank_runner.py --device PC
```

`search`, `search_device`, `open_home`, `run_task`, `watch_queue`는 `n_rank`의 함수 시그니처를 유지한다. `search`와 `run_task`의 결과 구조도 유지하며 `link`에는 열린 메인 주소가 들어간다. 서버·테더링 함수는 기존 모듈을 가져올 수 있도록 남겨 두었으며, 외부 요청을 보내지 않는다.

테스트 실행 시 네이버 뉴스 목록에서 기사마다 클릭 전 3~5초 기다린다. 기사를 열면 작업 중인 Chrome 창을 앞으로 가져오고 실제 마우스 커서를 창 중앙으로 옮긴다. 10초 동안 휠을 1~3칸씩 내리며, 입력 사이에는 2~4초 기다린다. 다른 창으로 전환하거나 마우스가 Chrome 창 밖으로 나가면 스크롤을 중지한다. 기사 3개를 본 뒤 검색창이 보이는 네이버 메인으로 돌아온다.

`func.py`를 `n_rank`에 복사한 뒤 `from func import click_news_and_back`을 추가하고, 메인을 연 다음 `click_news_and_back(page)`를 호출한다. 테스트가 끝나면 `scroll_from_center(page, 10)`을 지우고 바로 아래 `scroll_from_center(page, [22, 35])`의 주석을 해제한다.

뉴스가 끝나면 **잠깐 대기!** 알림이 뜬다. **OK**를 누르고 2분 안에 Chrome에서 키워드를 직접 검색한다. 검색 결과가 열리면 지도 외의 결과 하나를 열어 10초 동안 스크롤한 뒤 원래 검색 화면으로 돌아온다.
