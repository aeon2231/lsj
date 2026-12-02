# CLAUDE.md

## 인스타그램 스킬 (취없예 채널)

- `.claude/skills/ig-*` 스킬 13개는 https://github.com/Jakeschincariol/instagram-agent-skill 에서 가져왔다 (MIT, `.claude/skills/INSTAGRAM_SKILLS_LICENSE`).
- 스킬 안에서 `~/.claude/instagram/voice.md`를 읽으라고 하면, 이 저장소의 `.claude/instagram/voice.md`를 읽는다. 채널 말투는 이 파일에, 콘텐츠 기준(통과·탈락 조건, 대본 형식)은 `.claude/instagram/content-guide.md`에 있다.
- `log.md`, `swipe.md`, `plan.md`처럼 스킬이 `~/.claude/instagram/`에 쓰라고 하는 파일도 `.claude/instagram/`에 쓴다.
- `hookscore.py`, `beats.py`, `caption.py`, `detect.py`는 한국어를 세지 못한다. 한국어 대본에는 점수를 쓰지 말고 voice.md의 대본 문장 규칙으로 판단한다.
