"""기상청 인증키를 .env 에 안전하게 교체한다.

사용법:
    python scripts/set_kma_key.py <새인증키>
    set_key.bat <새인증키>          (Windows)

쓰기 전에 실제 기상청 API 로 키를 검증하므로,
오타난 키로 .env 가 망가지지 않는다.
"""

import io
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# Windows 기본 콘솔(cp949)에서 한글이 깨지거나 터지지 않게 UTF-8 로 고정
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
BACKUP_PATH = PROJECT_ROOT / ".env.bak"
VAR_NAME = "KMA_API_KEY"

KST = timezone(timedelta(hours=9))
NCST_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"


def verify_key(key: str) -> tuple[bool, str]:
    """기상청 초단기실황을 실제로 호출해 키가 살아있는지 확인한다."""
    now = datetime.now(KST)
    base = now if now.minute >= 40 else now - timedelta(hours=1)
    try:
        response = requests.get(
            NCST_URL,
            params={
                "serviceKey": key,
                "pageNo": 1,
                "numOfRows": 10,
                "dataType": "JSON",
                "base_date": base.strftime("%Y%m%d"),
                "base_time": base.strftime("%H00"),
                "nx": 55,
                "ny": 127,
            },
            timeout=10,
        )
    except requests.RequestException as exc:
        return False, f"네트워크 오류: {exc}"

    try:
        payload = response.json()
    except ValueError:
        snippet = response.text[:160].replace("\n", " ")
        return False, f"JSON 이 아닌 응답 (HTTP {response.status_code}): {snippet}"

    # 인증키 오류·트래픽 초과는 403 + OpenAPI_ServiceResponse 스키마로 온다.
    common = payload.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader")
    if common:
        return False, (
            f"[{common.get('returnReasonCode')}] {common.get('returnAuthMsg')}"
            f" ({common.get('errMsg')})"
        )

    header = payload.get("response", {}).get("header", {})
    code = header.get("resultCode")
    message = header.get("resultMsg", "UNKNOWN")
    if code != "00":
        return False, f"기상청 거부 [{code}] {message}"

    items = payload.get("response", {}).get("body", {}).get("items", {}).get("item", [])
    temps = [i.get("obsrValue") for i in items if i.get("category") == "T1H"]
    detail = f"기온 {temps[0]}°C" if temps else "자료 수신"
    return True, f"정상 (base {base:%Y%m%d %H}00, {detail})"


def write_key(key: str) -> None:
    """.env 의 KMA_API_KEY 만 바꾸고 나머지 줄과 주석은 그대로 둔다."""
    if ENV_PATH.exists():
        original = ENV_PATH.read_text(encoding="utf-8")
        BACKUP_PATH.write_text(original, encoding="utf-8")
        lines = original.splitlines()
    else:
        lines = [
            "# 기상청 단기예보 조회서비스 인증키 (data.go.kr 일반 인증키 Decoding)",
            "# 이 파일은 .gitignore 에 포함되어 커밋되지 않습니다.",
        ]

    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith(f"{VAR_NAME}="):
            lines[index] = f"{VAR_NAME}={key}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{VAR_NAME}={key}")

    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print("사용법: python scripts/set_kma_key.py <새인증키>")
        return 2

    key = sys.argv[1].strip().strip('"').strip("'")

    if "%" in key:
        print("[!] 키에 '%' 가 있습니다. Encoding 키를 복사하신 것 같습니다.")
        print("    data.go.kr 마이페이지에서 '일반 인증키 (Decoding)' 쪽을 쓰세요.")
        return 1

    print(f"[1/3] 기상청 API 로 새 키 검증 중... (길이 {len(key)}자)")
    ok, message = verify_key(key)
    if not ok:
        print(f"[X] 검증 실패: {message}")
        print("    .env 는 건드리지 않았습니다. 기존 키가 그대로 유지됩니다.")
        return 1
    print(f"[OK] {message}")

    print("[2/3] .env 갱신 중...")
    write_key(key)
    print(f"[OK] {ENV_PATH} 갱신 (이전 내용은 {BACKUP_PATH.name} 에 백업)")

    print("[3/3] 저장된 키로 재검증 중...")
    saved = ""
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(f"{VAR_NAME}="):
            saved = line.partition("=")[2].strip()
    ok, message = verify_key(saved)
    print(f"[{'OK' if ok else 'X'}] {message}")
    if not ok:
        return 1

    print("\n완료. 서버를 재시작하면 새 키가 적용됩니다 (run.bat).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
