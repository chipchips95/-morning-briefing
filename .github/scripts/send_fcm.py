"""새 브리핑 파일의 한줄평을 읽어 Firebase Cloud Messaging(토픽)으로 알림을 보낸다.

환경 변수
- FIREBASE_SERVICE_ACCOUNT: 서비스 계정 JSON 전체 (GitHub Secret)
- BRIEFING_FILE: 알림을 보낼 브리핑 마크다운 경로 (예: briefings/2026-12-07.md)
- FCM_TOPIC: 보낼 토픽 이름 (기본값 daily-briefing)
- SITE_URL: 공개 사이트 주소
- TEST_MESSAGE: 값이 있으면 브리핑 대신 이 문장으로 테스트 알림을 보낸다
"""
import json
import os
import re
import sys

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

SCOPES = ["https://www.googleapis.com/auth/firebase.messaging"]


def read_briefing(path):
    md = open(path, encoding="utf-8").read()
    date = os.path.basename(path)[:10]
    title_m = re.search(r"^# (.+)$", md, re.M)
    one_m = re.search(r"\*\*오늘의 한줄평:\*\*\s*(.+)", md)
    title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else f"모닝 브리핑 {date}"
    body = one_m.group(1).strip() if one_m else "오늘의 브리핑이 올라왔어요."
    body = re.sub(r"\*\*(.+?)\*\*", r"\1", body)
    return date, title, body


def parse_service_account(raw):
    """Secret에 붙여 넣을 때 맨 앞뒤 중괄호가 빠졌거나 base64로 넣은 경우도 받아 준다."""
    candidates = [raw]
    if not raw.startswith("{"):
        fixed = raw.rstrip().rstrip(",")
        candidates.append("{" + fixed + ("" if fixed.endswith("}") else "}"))
    try:
        import base64
        candidates.append(base64.b64decode(raw, validate=True).decode("utf-8"))
    except Exception:
        pass
    for c in candidates:
        try:
            info = json.loads(c)
            if isinstance(info, dict) and info.get("private_key") and info.get("project_id"):
                return info
        except Exception:
            continue
    keys = re.findall(r'"([a-z_]+)"\s*:', raw)[:12]
    raise SystemExit(
        "FIREBASE_SERVICE_ACCOUNT 형식을 읽지 못했습니다. 서비스 계정 JSON 파일 내용을 { 부터 } 까지 전부 붙여 넣어 주세요. "
        f"(시작 글자: {raw[:1]!r}, 길이: {len(raw)}, 보이는 키: {keys})"
    )


def main():
    raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
    if not raw:
        print("::notice::FIREBASE_SERVICE_ACCOUNT 시크릿이 없어 알림을 건너뜁니다.")
        return 0
    info = parse_service_account(raw)
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    creds.refresh(Request())

    topic = os.environ.get("FCM_TOPIC", "daily-briefing")
    site = os.environ.get("SITE_URL", "").rstrip("/") + "/"
    test = os.environ.get("TEST_MESSAGE", "").strip()

    if test:
        date, title, body = "", "☀️ 모닝 브리핑 테스트", test
    else:
        path = os.environ.get("BRIEFING_FILE", "")
        if not path or not os.path.exists(path):
            print("::notice::새 브리핑 파일이 없어 알림을 건너뜁니다.")
            return 0
        date, title, body = read_briefing(path)

    url = site + (f"#d-{date}" if date else "")
    message = {
        "message": {
            "topic": topic,
            "notification": {"title": title, "body": body[:240]},
            "data": {"date": date, "url": url},
            "android": {
                "priority": "high",
                "notification": {"channel_id": "briefing"},
            },
        }
    }
    resp = requests.post(
        f"https://fcm.googleapis.com/v1/projects/{info['project_id']}/messages:send",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json; UTF-8"},
        data=json.dumps(message, ensure_ascii=False).encode("utf-8"),
        timeout=30,
    )
    print("FCM 응답:", resp.status_code, resp.text[:300])
    return 0 if resp.ok else 1


sys.exit(main())
