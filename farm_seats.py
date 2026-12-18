"""本机分屏角色和模型。配置缺省时保留原来的双助手。"""
import ipaddress
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


DEFAULTS = {
    "p2": {"name": "Codex", "backend": "codex", "model": "gpt-6.3-astra"},
    "p3": {"name": "Gemini", "backend": "agy", "model": "gemini-4-neon-medium"},
}
FIELDS = {"p2": (3, 7, 38, 37), "p3": (3, 43, 38, 74), "p4": (42, 43, 76, 74)}


def load_seats(path=None):
    if path is None:
        path = os.environ.get("STARDEW_TRIO_CONFIG")
        if not path:
            path = Path(__file__).with_name("farm_seats.json")
            if not path.is_file():
                return {s: dict(data, plot=FIELDS[s]) for s, data in DEFAULTS.items()}
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or set(data) != {"seats"}:
        raise ValueError("配置文件顶层应为 seats")
    seats = data["seats"]
    if not isinstance(seats, dict) or not seats or not seats.keys() <= FIELDS.keys():
        raise ValueError("seats 需要从 p2、p3、p4 中选择 1 至 3 个助手")
    result = {}
    names = set()
    for seat in sorted(seats):
        cfg = seats[seat]
        if not isinstance(cfg, dict) or cfg.get("backend") not in ("codex", "agy", "openai"):
            raise ValueError(f"{seat} 的 backend 应为 codex、agy 或 openai")
        keys = {"name", "model", "backend", "plot"}
        if cfg["backend"] == "openai":
            keys.update(("base_url", "api_key_env"))
            url = cfg.get("base_url")
            u = urlsplit(url if isinstance(url, str) else "")
            if (not u.hostname or u.scheme not in ("https", "http") or u.username is not None
                    or u.query or u.fragment or u.port == 0):
                raise ValueError(f"{seat} 请填纯 API 根地址。凭据用 api_key_env 指定环境变量名")
            if u.scheme == "http" and u.hostname != "localhost":
                try:
                    local = ipaddress.ip_address(u.hostname).is_loopback
                except ValueError:
                    local = False
                if not local:
                    raise ValueError(f"{seat} 远端模型请使用 HTTPS")
            if "api_key_env" in cfg and (not isinstance(cfg["api_key_env"], str)
                    or not re.fullmatch("[A-Za-z_][A-Za-z_0-9]*", cfg["api_key_env"])):
                raise ValueError(f"{seat} 的 api_key_env 必须是环境变量名")
        if cfg.keys() - keys:
            raise ValueError(f"{seat} 配置含未知字段，禁止直接填写密钥")
        for key in ("name", "model"):
            value = cfg.get(key)
            if not isinstance(value, str) or not value.strip() or value != value.strip() or not value.isprintable():
                raise ValueError(f"{seat} 的 {key} 应为非空名称")
        if cfg["name"].casefold() in names:
            raise ValueError("请给每个农场工设置不同的角色名，模型可以相同")
        names.add(cfg["name"].casefold())
        plot = cfg.get("plot", FIELDS[seat])
        if (not isinstance(plot, (list, tuple)) or len(plot) != 4
                or not all(type(n) is int and 0 <= n <= 300 for n in plot)
                or plot[0] > plot[2] or plot[1] > plot[3]):
            raise ValueError(f"{seat} 的 plot 需填 [左, 上, 右, 下] 四个格子坐标")
        for other in result.values():
            x, y, right, bottom = other["plot"]
            if x <= plot[2] and plot[0] <= right and y <= plot[3] and plot[1] <= bottom:
                raise ValueError(f"{seat} 的责任田与其他席位重叠")
        result[seat] = dict(cfg, plot=tuple(plot))
    return result


ASSISTANTS = load_seats()
SEATS = {s: info["name"] for s, info in ASSISTANTS.items()}
PLOTS = {s: info["plot"] for s, info in ASSISTANTS.items()}
