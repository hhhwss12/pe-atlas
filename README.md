# PE Atlas

PlanetEarth 서버의 주민, 마을, 국가, 경제 지표를 보는 웹사이트입니다.
사이트는 **GitHub Pages** 에서 24시간 무료로 열려 있고, 데이터는 **내 PC** 가 10분마다 모아서 올립니다.

## 작동 방식

PlanetEarth API 는 데이터센터 IP(GitHub Actions, 클라우드 서버 등)의 요청을 막기 때문에 수집은 PC 에서 합니다.

1. Windows 예약 작업이 10분마다 `publish.py` 를 실행합니다.
2. `collect.py` 가 API 에서 마을/국가/주민 전체 데이터와 접속자 목록을 받습니다.
   직전 상태와 비교해 활동 기록(마을 가입·탈퇴, 칭호, 시장 교체 등)을 만들고, 경제 지표를 차트 기록에 더합니다.
3. 누적 기록(`data/`)은 `main` 브랜치에, 화면용 파일(`site/`)은 `gh-pages` 브랜치에 올립니다.
   `gh-pages` 는 만들어 낸 결과물이라 이력을 남기지 않고 매번 커밋 하나로 덮어씁니다.
   하루에 한 번 지난 사이트 파일과 이틀 지난 관리자 백업을 `.git` 에서 지웁니다(`tidy_repo`).
4. GitHub Pages 가 `gh-pages` 브랜치를 사이트로 공개합니다.

PC 가 꺼져 있거나 로그아웃한 동안에는 갱신이 멈추고, 사이트는 마지막 데이터를 보여줍니다. 30분 넘게 멈추면 사이트 위쪽에 알림이 뜹니다.

## 페이지

| 페이지 | 내용 |
| --- | --- |
| 대시보드 | 서버 현황과 24시간 변화, 경제 차트, 최근 활동 |
| 순위 | 주민·마을·국가 순위. 마을·국가는 최근 7일 증감과 증가순 정렬 |
| 접속자 | 지금 접속 중인 주민, 24시간·7일 최고, 요일·시간대별 평균 접속자 |
| 외교 | 동맹·적대 관계도, 동맹으로 이어진 블록, 적대 목록, 최근 외교 변화 |
| 활동 기록 | 가입·탈퇴·이름 변경·외교 등. 이름으로 찾기 |
| 마을·국가 | 상세 정보와 주민 수·금고·클레임 추이 차트 |

마을·국가 추이는 한 시간마다 `data/trends.jsonl` 에 남깁니다. 7일이 지나면 6시간에 하나, 60일이 지나면 하루에 하나만 남기고 400일 뒤에 버립니다.
2026-12-07 ~ 12-27 구간은 옛 사이트 파일에서 되살린 것이라 12-12 ~ 12-20 과 12-25 에는 주민 수와 마을 수만 있습니다.

## 설치 (PC)

```powershell
git clone https://github.com/hhhwss12/pe-atlas.git
cd pe-atlas
python publish.py          # 한 번 실행해 보기 (처음엔 GitHub 승인 창이 뜰 수 있음)
.\install-task.ps1         # 10분마다 자동 실행 등록
```

- 자동 실행 해제: `.\install-task.ps1 -Remove`
- 지금 바로 업데이트: `pythonw update-now.py` (바탕 화면 바로 가기로 만들어 두면 편합니다). 브라우저에 진행 화면(사이트와 같은 디자인)이 열려 단계별 진행과 GitHub Pages 반영까지 보여줍니다. 이미 자동 수집이 돌고 있으면 그 진행을 보여줍니다.
- 실행 기록: `publish.log`
- **닉네임:** API 요청의 User-Agent 에 넣는 마인크래프트 닉네임은 기본 `JD_Hasung` 입니다. 환경 변수 `PE_NICKNAME` 으로 바꿀 수 있습니다.
- **Pages 설정:** 저장소 **Settings → Pages → Source** 를 **Deploy from a branch**, 브랜치 `gh-pages` / `(root)` 로 둡니다.

## 여러 PC 에서 수집하기

이 PC 가 꺼져 있어도 다른 PC 가 수집을 이어받을 수 있습니다.

```powershell
git clone https://github.com/hhhwss12/pe-atlas.git
cd pe-atlas
powershell -ExecutionPolicy Bypass -File .\setup-pc.ps1   # 관리자 비밀번호 입력, 자동 실행·바로 가기 등록
```

- 동맹체 목록과 추적 기록은 관리자 비밀번호로 암호화해 `private` 브랜치에 한 커밋으로 덮어써 둡니다(`sync.py`). 비밀번호가 없으면 풀 수 없습니다.
- 수집할 때마다 다른 PC 가 더 최근에 올린 기록이 있으면 먼저 받습니다.
- 다른 PC 가 15분 안에 수집했으면 자동 수집은 건너뜁니다. 그래서 수집하던 PC 가 계속 맡고, 멈추면 15~25분 안에 다른 PC 가 넘겨받습니다. "지금 업데이트" 버튼은 1분만 기다립니다.
- 동맹체 목록(`alliances.json`)은 한 PC 에서만 고치세요. 다음 수집 때 다른 PC 로 퍼집니다.
- PC 이름은 컴퓨터 이름을 씁니다(바꾸려면 환경 변수 `PE_MACHINE`). 공개 저장소에는 이름 대신 해시만 남습니다.

## 관리자 페이지 (동맹체 현황)

사이트 맨 아래 **관리자** 링크(`#/admin`)에서 비밀번호를 넣으면 동맹체별 접속자, 국고·마을 금고·주민 잔고 합계,
국가별 비교, 외교 변화를 봅니다.

사이트는 누구나 파일을 받을 수 있는 정적 호스팅이라, 관리자 데이터(`data/admin.json`)는 **비밀번호로 암호화**해서 올립니다.
비밀번호와 동맹체 목록은 수집하는 PC 에만 두고 GitHub 에는 올리지 않습니다(`.gitignore`).

| PC 의 파일 | 내용 |
| --- | --- |
| `admin-password.txt` | 관리자 비밀번호 한 줄. 바꾸면 다음 수집부터 새 비밀번호로 열립니다. (환경 변수 `PE_ADMIN_PASSWORD` 도 가능) |
| `alliances.json` | 동맹체 목록 |

```json
{
  "alliances": [
    { "name": "우리 동맹", "note": "선택 설명", "nations": ["국가A", "국가 B", "U.S.A."] }
  ]
}
```

- `"watch": true` 를 붙인 동맹체는 국민의 돈 쓰임새(거래소 구매, 송금, 금고 입금, 판매, 땅 확장)를 추정해 보여줍니다(`spend.py`).
- **전략 물자** 탭: 광물 자원·군수 물자 거래소 거래를 모아 판 사람·산 사람(추정), 단가, 동맹체/국가별 매매, 현재 매물을 보여줍니다.
  품목과 키워드는 `strategic.py` 의 `MINERALS`, `MILITARY` 에서 고칩니다.
- 추적 기록(`admin-history.jsonl`, `admin-spend*.json*`, `admin-trades.jsonl`)도 PC 에만 둡니다.
- `nations` 의 이름은 대소문자, 공백/밑줄, 끝의 마침표 차이를 무시하고 맞춥니다.
- 서버에 없는 국가 이름은 동맹체 페이지에 경고로 표시됩니다.
- 저장하면 다음 수집(최대 10분) 때 반영됩니다.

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
| `trends.py` | 마을·국가 규모 추이 기록과 7일 증감 계산 |
| `renames.py` | 주민·마을·국가 이름이 바뀌어도 고유 ID 로 알아보고 기록을 새 이름으로 이어 가기 |
| `datasync.py` | 여러 PC 의 누적 기록(`data/`)이 충돌하면 합치기 |
| `update-now.py`, `progress.py` | 지금 업데이트 버튼과 진행 화면, 수집 단계 기록(`progress.json`) |
| `install-task.ps1` | 10분마다 `publish.py` 를 실행하는 예약 작업 등록/해제 |
| `data/` | 누적 기록 (`history.jsonl` 서버 지표, `events.jsonl` 활동, `trends.jsonl` 마을·국가 추이, `snapshot.json` 직전 상태) |

## API 사용량

실행마다 `/town/bulk`, `/nation/bulk`, `/resident/bulk`, `/online` 을 한 번씩 부릅니다(bulk 한도: 엔드포인트당 분당 약 2회).
