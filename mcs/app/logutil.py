"""
사람이 읽기 쉬운 컬러 박스 로그 유틸 (MCS 측).
RMS 로 보내는 REQ / 받는 RES / 받는 EVT 를 raw JSON 덤프 대신 박스 형태로 출력한다.

팔레트는 흰색/노란색/빨간색 계열로 통일했다:
  - 흰색 = 정상/성공
  - 노란색 = 요청(REQ)·이벤트(EVT)·경고
  - 빨간색 = 실패/오류
"""
import json
import logging
import unicodedata

RESET = "\033[0m"
BOLD = "\033[1m"

FG = {
    "white": "\033[97m",
    "yellow": "\033[93m",
    "red": "\033[91m",
}


def c(text: str, color: str, bold: bool = True) -> str:
    code = FG.get(color, "")
    prefix = BOLD if bold else ""
    return f"{prefix}{code}{text}{RESET}"


def pretty(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


# ============================================================================
# 박스 렌더링 — RMS REQ/RES/EVT 페이로드를 raw JSON 대신 사람이 읽기 좋은 상자로
# ============================================================================
def _dwidth(s: str) -> int:
    """한글 등 전각 문자는 터미널에서 2칸을 차지하므로 정렬용 폭을 따로 계산한다."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in s)


def _pad(s: str, width: int) -> str:
    return s + " " * max(0, width - _dwidth(s))


def render_box(title: str, lines: list) -> str:
    content_width = max([_dwidth(l) for l in lines] + [_dwidth(title) + 2, 36])
    total_dashes = content_width + 2  # ┌...┐ 내부 대시 총 길이 (모서리 문자 제외)
    fill = total_dashes - _dwidth(title) - 2  # " title " 좌우로 나눠 채울 대시 수
    left, right = fill // 2, fill - fill // 2
    top = "┌" + "─" * left + f" {title} " + "─" * right + "┐"
    body = ["│ " + _pad(l, content_width) + " │" for l in lines]
    bottom = "└" + "─" * total_dashes + "┘"
    return "\n".join([top] + body + [bottom])


def _summarize_item(item: dict) -> str:
    for key in ("name", "label", "run_id", "action_id", "unit_id", "scenario_id", "zone_no", "amr_id"):
        if key in item:
            rest = {k: v for k, v in item.items() if k != key and not isinstance(v, (dict, list))}
            extra = ", ".join(f"{k}={v}" for k, v in list(rest.items())[:3])
            return f"{item[key]} ({extra})" if extra else str(item[key])
    return str(item)


def _flatten_lines(data, indent: int = 0) -> list:
    """dict/list/scalar 를 보기 좋은 줄 목록으로 변환한다 (재귀, 중첩은 들여쓰기)."""
    pad = "  " * indent
    lines = []
    if isinstance(data, dict):
        if not data:
            lines.append(f"{pad}(empty)")
        for k, v in data.items():
            label = k.replace("_", " ").title()
            if isinstance(v, dict):
                lines.append(f"{pad}{label}:")
                lines.extend(_flatten_lines(v, indent + 1))
            elif isinstance(v, list):
                if not v:
                    lines.append(f"{pad}{label} : []")
                elif all(isinstance(x, dict) for x in v):
                    lines.append(f"{pad}{label} : ({len(v)})")
                    for item in v:
                        lines.append(f"{pad}  - {_summarize_item(item)}")
                else:
                    lines.append(f"{pad}{label} : {', '.join(str(x) for x in v)}")
            else:
                lines.append(f"{pad}{label} : {v}")
    else:
        lines.append(f"{pad}{data}")
    return lines


def _fmt_run_config(data: dict) -> str:
    lines = [
        "Action",
        f"  • Max Retries   : {data.get('action_max_retries')}",
        f"  • Retry Delay   : {data.get('action_retry_delay')} s",
        "",
        "Timeout",
        f"  • Task          : {data.get('task_timeout')} s",
        f"  • Zone Arrival  : {data.get('zone_arrival_timeout')} s",
        f"  • Action Step   : {data.get('action_step_timeout')} s",
    ]
    return render_box("Run Config", lines)


def _fmt_charge_policy(data: dict) -> str:
    lines = [
        "Battery Threshold",
        f"  • Low           : {data.get('low_battery_threshold')} %",
        f"  • Full          : {data.get('full_charge_threshold')} %",
        f"  • Critical      : {data.get('critical_threshold')} %",
        "",
        "Charge",
        f"  • Timeout       : {data.get('charge_timeout')} s",
        f"  • Auto Resume   : {'ON' if data.get('auto_resume') else 'OFF'}",
    ]
    return render_box("Charge Policy", lines)


def _fmt_run_detail(data: dict) -> str:
    total = data.get("total") or 0
    step = data.get("step_index") or 0
    pct = f"{round(step / total * 100)}%" if total else "—"
    lines = [
        f"Run #{data.get('run_id')}  ·  AMR {data.get('amr_id')}  ·  Scenario {data.get('scenario_id')}",
        f"  • State    : {data.get('state')}",
        f"  • Progress : {step}/{total}  ({pct})",
        f"  • Started  : {data.get('started_at') or '—'}",
    ]
    if data.get("fail_code"):
        lines += ["", "Failure", f"  • Code   : {data.get('fail_code')}", f"  • Detail : {data.get('fail_detail')}"]
    return render_box("Run Status", lines)


_COMMAND_FORMATTERS = {
    "get_run_config": _fmt_run_config,
    "set_run_config": _fmt_run_config,
    "get_policy": _fmt_charge_policy,
    "set_policy": _fmt_charge_policy,
    "get_run": _fmt_run_detail,
}


def format_data_box(command, data) -> str:
    if not isinstance(data, dict):
        return render_box(str(command or "data"), [str(data)])
    fmt = _COMMAND_FORMATTERS.get(command)
    if fmt:
        try:
            return fmt(data)
        except Exception:
            pass
    return render_box(command or "data", _flatten_lines(data))


# ============================================================================
# REQ / RES / EVT 로그
# ============================================================================
def log_req(logger: logging.Logger, msg: dict):
    command = msg.get("command")
    header = c(f"──▶ REQ  {command}", "yellow")
    args = msg.get("args") or {}
    box = render_box("Request", _flatten_lines(args) if args else ["(no args)"])
    logger.info("%s\n%s", header, c(box, "yellow", bold=False))


def log_res(logger: logging.Logger, msg: dict, command: str | None = None):
    ok = msg.get("ok")
    label = command or "response"
    if ok:
        header = c(f"◀── RES  {label} (OK)", "white")
        box = format_data_box(command, msg.get("data", {}))
        logger.info("%s\n%s", header, c(box, "white", bold=False))
    else:
        err = msg.get("error", {})
        header = c(f"◀── RES  {label} (FAIL: {err.get('code')})", "red")
        box = render_box("Error", [f"Code    : {err.get('code')}", f"Message : {err.get('message')}"])
        logger.info("%s\n%s", header, c(box, "red", bold=False))


def log_evt(logger: logging.Logger, msg: dict):
    event = msg.get("event", "event")
    header = c(f"◀── EVT  {event}", "yellow")
    box = render_box(event, _flatten_lines(msg.get("data") or {}))
    logger.info("%s\n%s", header, c(box, "white", bold=False))


class TaggedFormatter(logging.Formatter):
    """일반 info/warning 로그에 [MCS] 태그와 레벨별 색상을 입힌다."""

    def __init__(self, tag: str, tag_color: str):
        super().__init__(f"%(asctime)s [{c(tag, tag_color)}] %(levelname)s %(message)s",
                          datefmt="%H:%M:%S")

    def format(self, record: logging.LogRecord) -> str:
        if record.levelno >= logging.ERROR and "\033[" not in str(record.msg):
            record.msg = c(str(record.msg), "red")
        elif record.levelno >= logging.WARNING and "\033[" not in str(record.msg):
            record.msg = c(str(record.msg), "yellow")
        return super().format(record)
