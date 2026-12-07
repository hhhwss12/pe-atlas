# PlanetEarth Tracker

PlanetEarth 서버의 주민, 마을, 국가, 경제 지표를 보는 웹사이트입니다.
서버 없이 **GitHub Actions + GitHub Pages** 만으로 무료로 돌아갑니다.

## 작동 방식

1. GitHub Actions 가 10분마다 `collect.py` 를 실행합니다.
   - PlanetEarth API 에서 마을/국가/주민 전체 데이터와 접속자 목록을 받습니다.
   - 직전 상태와 비교해 활동 기록(마을 가입·탈퇴, 칭호, 시장 교체 등)을 만들고, 경제 지표를 차트 기록에 더합니다.
   - 기록(`data/`)은 이 저장소에 커밋되어 다음 실행으로 이어집니다.
   - 화면에 쓸 JSON 과 페이지(`site/`)를 만들어 GitHub Pages 에 배포합니다.
2. 브라우저는 GitHub Pages 의 정적 파일만 읽습니다. 서버가 없으니 꺼지거나 회수될 일이 없습니다.

GitHub 예약 실행은 붐빌 때 몇 분에서 십몇 분 늦어질 수 있습니다.
저장소에 60일 동안 활동이 없으면 GitHub 이 예약 실행을 멈출 수 있는데, 이때는 Actions 탭에서 다시 켜면 됩니다.

## 설정

- **닉네임:** API 요청의 User-Agent 에 넣는 마인크래프트 닉네임은 기본 `JD_Hasung` 입니다.
  바꾸려면 저장소 **Settings → Secrets and variables → Actions → Variables** 에 `PE_NICKNAME` 을 추가합니다.
- **Pages:** **Settings → Pages → Source** 를 **GitHub Actions** 로 둡니다.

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
| `data/` | 누적 기록 (`history.jsonl`, `events.jsonl`, `snapshot.json`) |
| `.github/workflows/collect.yml` | 10분마다 수집·배포 |

## API 사용량

실행마다 `/town/bulk`, `/nation/bulk`, `/resident/bulk`, `/online` 을 한 번씩 부릅니다(bulk 한도: 엔드포인트당 분당 약 2회).
