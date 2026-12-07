# PlanetEarth Tracker

PlanetEarth 서버의 주민, 마을, 국가, 경제 지표를 보는 웹사이트입니다.
사이트는 **GitHub Pages** 에서 24시간 무료로 열려 있고, 데이터는 **내 PC** 가 10분마다 모아서 올립니다.

## 작동 방식

PlanetEarth API 는 데이터센터 IP(GitHub Actions, 클라우드 서버 등)의 요청을 막기 때문에 수집은 PC 에서 합니다.

1. Windows 예약 작업이 10분마다 `publish.py` 를 실행합니다.
2. `collect.py` 가 API 에서 마을/국가/주민 전체 데이터와 접속자 목록을 받습니다.
   직전 상태와 비교해 활동 기록(마을 가입·탈퇴, 칭호, 시장 교체 등)을 만들고, 경제 지표를 차트 기록에 더합니다.
3. 누적 기록(`data/`)은 `main` 브랜치에, 화면용 파일(`site/`)은 `gh-pages` 브랜치에 올립니다.
   `gh-pages` 는 하루에 한 번 이력을 새로 시작해 저장소가 커지지 않게 합니다.
4. GitHub Pages 가 `gh-pages` 브랜치를 사이트로 공개합니다.

PC 가 꺼져 있거나 로그아웃한 동안에는 갱신이 멈추고, 사이트는 마지막 데이터를 보여줍니다. 차트에는 그 구간이 비어 보입니다.

## 설치 (PC)

```powershell
git clone https://github.com/hhhwss12/planetearth-tracker.git
cd planetearth-tracker
python publish.py          # 한 번 실행해 보기 (처음엔 GitHub 승인 창이 뜰 수 있음)
.\install-task.ps1         # 10분마다 자동 실행 등록
```

- 자동 실행 해제: `.\install-task.ps1 -Remove`
- 실행 기록: `publish.log`
- **닉네임:** API 요청의 User-Agent 에 넣는 마인크래프트 닉네임은 기본 `JD_Hasung` 입니다. 환경 변수 `PE_NICKNAME` 으로 바꿀 수 있습니다.
- **Pages 설정:** 저장소 **Settings → Pages → Source** 를 **Deploy from a branch**, 브랜치 `gh-pages` / `(root)` 로 둡니다.

## 로컬에서 확인

```powershell
python collect.py
python -m http.server 8000 -d site
```

http://127.0.0.1:8000 을 엽니다. Python 3.9 이상이면 되고 설치할 패키지는 없습니다.

## 파일

| 경로 | 내용 |
| --- | --- |
| `core.py` | API 수집, 인덱스, 활동 기록 비교, 차트 기록 |
| `collect.py` | 한 번 수집하고 `site/` 를 만듦 |
| `static/` | 화면 (프레임워크 없는 단일 페이지 앱, `#/town/이름` 형태 주소) |
| `publish.py` | 수집 후 `data/` 는 main, `site/` 는 gh-pages 로 올림 |
| `install-task.ps1` | 10분마다 `publish.py` 를 실행하는 예약 작업 등록/해제 |
| `data/` | 누적 기록 (`history.jsonl`, `events.jsonl`, `snapshot.json`) |

## API 사용량

실행마다 `/town/bulk`, `/nation/bulk`, `/resident/bulk`, `/online` 을 한 번씩 부릅니다(bulk 한도: 엔드포인트당 분당 약 2회).
