# 설치·키 안내 (스킬 폴더 안 사본)

README는 스킬 폴더에 복사되지 않아서, 설치 뒤에 필요한 안내만 여기 둔다. 정본은 GitHub README(https://github.com/jinnyjiinlee/k-realestate-skill).

## 인증키 받기 (사용자가 직접)
1. data.go.kr 회원가입·로그인
2. 아래 API를 하나씩 검색해 「활용신청」(활용 목적 「개인 학습」, 대부분 바로 자동 승인. 서버 반영까지 1~2시간 걸릴 수 있음)
   - 필수: 아파트 매매 실거래가 상세 자료 · 아파트 전월세 실거래가 자료 (국토교통부)
   - 필수: 청약홈 분양정보 조회 서비스 · 청약홈 청약접수 경쟁률 및 특별공급 신청현황 조회 서비스 (한국부동산원)
   - 선택: 오피스텔 매매 실거래가 자료 · 아파트 분양권전매 실거래가 자료 (국토교통부), 법정동코드 (행정안전부, 지역 코드 갱신용)
3. 마이페이지 → 개인 API 인증키 → 「일반 인증키(Encoding)」 복사 (Decoding 키도 됨)

## 키 저장 (Claude가 대신 해도 됨)
- 사용자가 키를 복사해 두었다고 하면 맥은 `mkdir -p ~/.config/k-realestate && pbpaste > ~/.config/k-realestate/data_go_kr.key && chmod 600 ~/.config/k-realestate/data_go_kr.key`, 윈도우 PowerShell은 `New-Item -ItemType Directory -Force "$HOME\.config\k-realestate" | Out-Null; Get-Clipboard | Set-Content "$HOME\.config\k-realestate\data_go_kr.key"`
- 리눅스는 `wl-paste`나 `xclip -selection clipboard -o`로 같은 파일에 저장한다. 둘 다 없으면 사용자가 터미널에서 `mkdir -p ~/.config/k-realestate && printf '인증키 붙여넣고 엔터: ' && read -rs KEY && echo && printf '%s\n' "$KEY" > ~/.config/k-realestate/data_go_kr.key && unset KEY`를 직접 치게 한다(키 입력을 기다려서 Claude가 대신 못 친다)
- 키를 대화창에 붙여 넣었으면 그 값을 같은 파일에 한 줄로 저장한다. 키를 답장에 다시 적지 않는다
- 「키 복사했어」는 직접 쳐서 보내 달라고 한다(그 말을 복사해 붙이면 클립보드가 키 대신 그 글로 바뀐다)
- 저장 뒤 `python3 doctor.py`(scripts 폴더). 「안 됨」 줄의 안내만 전한다. 마지막 줄이 「다 됐어요」면 끝. 방금 활용신청했는데 API가 전부 거절되면 키를 다시 받게 하지 말고 1~2시간 뒤 다시 점검하자고 한다(키 모양은 doctor가 이미 봤다)

## 스킬 업데이트 (「k-realestate 스킬 업데이트해 줘」)
- 받기 전에 고친 흔적을 본다: `~/.claude/skills/k-realestate`가 링크(`ls -ld`에 `->`)거나, `diff -rq -x __pycache__ -x .DS_Store ~/k-realestate-skill/k-realestate ~/.claude/skills/k-realestate`에 다른 파일이 나오거나, `~/k-realestate-skill/.git`이 있을 때 `git -C ~/k-realestate-skill status --porcelain`에 줄이 나오면 「지금 스킬 폴더가 받은 원본과 달라요. 새 버전으로 바꾸면 고친 내용이 덮여요. 바꿀까요?」라고 묻는다. 홈 폴더에 `k-realestate-skill`이 없어 견줄 원본이 없을 때도 같은 질문을 한다. 윈도우라 `diff`·`ls -ld`를 못 쓸 때도 견주지 말고 같은 질문을 한다. 「아니」면 받지 않고 doctor 점검만
- `git pull`이 ZIP 폴더 말고 다른 이유(충돌 등)로 실패하면 더 진행하지 않고 오류 첫 줄을 전한다
- 맥·리눅스: `cd ~ && if [ -d k-realestate-skill/.git ]; then git -C k-realestate-skill pull; else git clone https://github.com/jinnyjiinlee/k-realestate-skill.git; fi && mkdir -p ~/.claude/skills && rm -rf ~/.claude/skills/k-realestate && cp -r ~/k-realestate-skill/k-realestate ~/.claude/skills/`
- 홈 폴더의 `k-realestate-skill`에 `.git`이 없으면(예전에 ZIP으로 받은 폴더) 위 줄의 `git clone`이 「already exists」로 실패한다(`git pull`의 「not a git repository」도 같은 경우). `git`이 없을 때도 같다. 그러면 `cd ~ && curl -fL -o k-realestate-skill.zip https://github.com/jinnyjiinlee/k-realestate-skill/archive/refs/heads/main.zip && rm -rf k-realestate-skill-main && unzip -q k-realestate-skill.zip && rm -rf k-realestate-skill && mv k-realestate-skill-main k-realestate-skill && rm k-realestate-skill.zip` 뒤 위 줄의 `mkdir`부터
- 윈도우 PowerShell: `git -C "$HOME\k-realestate-skill" pull; Remove-Item -Recurse -Force "$HOME\.claude\skills\k-realestate"; Copy-Item -Recurse "$HOME\k-realestate-skill\k-realestate" "$HOME\.claude\skills\"` (지우지 않고 `Copy-Item`하면 폴더 안에 한 겹 더 들어간다). PowerShell은 앞 명령이 실패해도 다음을 실행하니 한 줄씩 치고, `pull`에서 오류가 나면 멈춘다. 명령마다 처음 폴더로 돌아갈 수 있으니 `cd ~`에 기대지 말고 `$HOME\…` 전체 경로로 친다. git이 없으면 `Invoke-WebRequest https://github.com/jinnyjiinlee/k-realestate-skill/archive/refs/heads/main.zip -OutFile "$HOME\k-realestate-skill.zip"; Expand-Archive "$HOME\k-realestate-skill.zip" -DestinationPath $HOME -Force`, 있던 `$HOME\k-realestate-skill`을 지우고 `Rename-Item "$HOME\k-realestate-skill-main" k-realestate-skill` 뒤 위의 스킬 폴더 지우기·복사 두 명령
- 키 파일·관심 단지 목록(`~/.config/k-realestate/`)은 그대로 남는다. 끝나면 `python3 doctor.py`를 한 번 돌리고 「Claude Code를 새로 열면 새 버전이 잡혀요」라고 전한다

## 스킬 지우기 (「k-realestate 스킬 지워 줘」)
- 지우기 전에 무엇을 지울지 한 번 묻는다(1. 스킬만 2. 키·관심 단지·캐시까지 3. 받아 둔 원본까지 전부). 키 파일은 지우면 data.go.kr에서 다시 복사해야 한다
- 1: `rm -rf ~/.claude/skills/k-realestate` / 2: 더해서 `rm -rf ~/.config/k-realestate ~/.cache/k-realestate` / 3: 더해서 `rm -rf ~/k-realestate-skill`. 윈도우는 같은 경로를 `Remove-Item -Recurse -Force "$HOME\..."`로
- 매일 자동 확인을 넣었다면 `crontab -e`에서 그 줄을 지우라고 전한다(`~/k-realestate-watch.log`도). 만든 리포트(대화하던 폴더의 `k-realestate-reports/`)는 따로 남는다고 알려 준다
- 지운 뒤 Claude Code를 새로 열면 스킬이 더 이상 잡히지 않는다

## 매일 자동 확인 (사용자가 직접 넣게 안내)
`crontab -e`를 열고 한 줄을 넣으면 매일 아침 9시에 관심 단지를 확인하고 결과를 `~/k-realestate-watch.log`에 쌓는다.

```
0 9 * * * cd ~/.claude/skills/k-realestate/scripts && (date; /usr/bin/python3 watch.py) >> ~/k-realestate-watch.log 2>&1
```

- `/usr/bin/python3`는 `which python3` 경로로 바꿔도 됨. 예약 실행엔 환경변수 키가 안 따라가니 키 파일을 쓴다
- 그만두려면 `crontab -e`에서 그 줄을 지운다. 윈도우는 「작업 스케줄러」
