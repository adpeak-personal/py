# 네이버 메인 테스트

`start_rank.cmd`를 더블클릭한 뒤 PC 또는 모바일을 선택하고 **시작**을 누르면 해당 네이버 메인 페이지가 열린다. **중지**를 누르거나 Chrome 창을 닫으면 실행이 끝난다.

기존 `n_rank/.venv`가 있으면 그대로 사용할 수 있다. 독립 실행 환경을 만들려면 `setup_rank.cmd`를 실행한다. 로그인 정보는 필요 없다.

```powershell
..\n_rank\.venv\Scripts\python.exe .\rank_runner.py --device PC
```

`search`, `search_device`, `open_home`, `run_task`, `watch_queue`는 `n_rank`의 함수 시그니처를 유지한다. `search`와 `run_task`의 결과 구조도 유지하며 `link`에는 열린 메인 주소가 들어간다. 서버·테더링 함수는 기존 모듈을 가져올 수 있도록 남겨 두었으며, 외부 요청을 보내지 않는다.
