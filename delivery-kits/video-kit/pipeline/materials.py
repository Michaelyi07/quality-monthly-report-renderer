"""素材登记与授权范围核对。

甲方验收标准里有一条是 "Use supplied materials only within their authorized scope"。
这一条没法靠眼睛看，只能靠机器比对：素材登记时把授权范围写成结构化字段，
剪辑时声明"我打算怎么用"，两者逐项求交集。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class License:
    """授权范围。字段留空表示"该项未授权/未声明"，核对时会判为风险项。"""

    source: str = ""                       # 素材来源方
    license_name: str = ""                 # 例如 CC-BY-4.0 / 客户自有 / 平台商用授权
    allowed_purposes: list[str] = field(default_factory=list)   # 例如 ["organic","paid_ads"]
    allowed_platforms: list[str] = field(default_factory=list)  # 例如 ["douyin","youtube","wechat"]
    allowed_territories: list[str] = field(default_factory=list)  # 例如 ["CN","WW"]
    allowed_ratios: list[str] = field(default_factory=list)     # 例如 ["16:9","9:16","1:1"]
    expiry: str = ""                       # ISO 日期，空 = 未声明
    derivative_allowed: bool | None = None  # 是否允许裁剪/调色/加字幕等二次加工
    attribution_required: bool | None = None
    written_proof: str = ""                # 授权凭证文件路径或编号

    @classmethod
    def from_dict(cls, d: dict) -> "License":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**known)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "license_name": self.license_name,
            "allowed_purposes": self.allowed_purposes,
            "allowed_platforms": self.allowed_platforms,
            "allowed_territories": self.allowed_territories,
            "allowed_ratios": self.allowed_ratios,
            "expiry": self.expiry,
            "derivative_allowed": self.derivative_allowed,
            "attribution_required": self.attribution_required,
            "written_proof": self.written_proof,
        }


@dataclass
class Material:
    id: str
    path: str
    kind: str = "video"        # video / audio / image / font
    license: License = field(default_factory=License)
    notes: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Material":
        lic = License.from_dict(d.get("license", {}) or {})
        return cls(
            id=d["id"],
            path=d["path"],
            kind=d.get("kind", "video"),
            license=lic,
            notes=d.get("notes", ""),
        )

    def exists(self) -> bool:
        return Path(self.path).exists()

    def sha256(self) -> str:
        if not self.exists():
            return ""
        h = hashlib.sha256()
        with open(self.path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()


def load_manifest(path: str | Path) -> list[Material]:
    """读取素材登记表。清单里的相对路径按清单文件所在目录解析。"""
    p = Path(path).resolve()
    data = json.loads(p.read_text(encoding="utf-8"))
    raw = data["materials"] if isinstance(data, dict) else data
    out = []
    for m in raw:
        mat = Material.from_dict(m)
        if mat.path and not Path(mat.path).is_absolute():
            mat.path = str((p.parent / mat.path).resolve())
        out.append(mat)
    return out


@dataclass
class ScopeFinding:
    material_id: str
    field: str
    planned: str
    allowed: str
    status: str      # PASS / FAIL / WARN
    detail: str = ""


def check_scope(
    materials: list[Material],
    usage: dict,
    today: str | None = None,
) -> list[ScopeFinding]:
    """usage 示例：
    {
      "purpose": "paid_ads",
      "platforms": ["douyin","youtube"],
      "territories": ["CN"],
      "ratios": ["16:9","9:16","1:1"],
      "derivative": true,
      "publish_date": "2026-09-20"
    }
    """
    import datetime

    publish_date = usage.get("publish_date") or today or datetime.date.today().isoformat()
    findings: list[ScopeFinding] = []

    def cmp_list(mid: str, field: str, planned: list[str], allowed: list[str], label: str):
        if not allowed:
            findings.append(
                ScopeFinding(mid, field, ",".join(planned) or "-", "(未声明)", "WARN",
                             f"素材未声明允许的{label}，使用前需向甲方书面确认")
            )
            return
        missing = [p for p in planned if p not in allowed]
        findings.append(
            ScopeFinding(
                mid, field, ",".join(planned) or "-", ",".join(allowed),
                "PASS" if not missing else "FAIL",
                "计划用法全部在授权范围内" if not missing else f"超出授权：{', '.join(missing)}",
            )
        )

    for m in materials:
        lic = m.license
        if not lic.license_name and not lic.written_proof:
            findings.append(
                ScopeFinding(m.id, "license_name", "-", "(空)", "FAIL",
                             "未登记授权类型与凭证，禁止进入成片")
            )
        else:
            findings.append(
                ScopeFinding(m.id, "license_name", "-", lic.license_name, "PASS",
                             f"凭证：{lic.written_proof or '（未填写）'}")
            )

        cmp_list(m.id, "purpose", [usage.get("purpose", "")] if usage.get("purpose") else [],
                 lic.allowed_purposes, "用途")
        cmp_list(m.id, "platforms", usage.get("platforms", []), lic.allowed_platforms, "投放平台")
        cmp_list(m.id, "territories", usage.get("territories", []), lic.allowed_territories, "地域")
        cmp_list(m.id, "ratios", usage.get("ratios", []), lic.allowed_ratios, "输出比例")

        if lic.expiry:
            status = "PASS" if publish_date <= lic.expiry else "FAIL"
            findings.append(
                ScopeFinding(m.id, "expiry", publish_date, lic.expiry, status,
                             "发布日在授权有效期内" if status == "PASS" else "授权已过期")
            )
        else:
            findings.append(
                ScopeFinding(m.id, "expiry", publish_date, "(未声明)", "WARN",
                             "未声明有效期，长期投放前需补齐")
            )

        if usage.get("derivative"):
            if lic.derivative_allowed is True:
                findings.append(ScopeFinding(m.id, "derivative", "需要二次加工", "允许", "PASS", ""))
            elif lic.derivative_allowed is False:
                findings.append(
                    ScopeFinding(m.id, "derivative", "需要二次加工", "禁止", "FAIL",
                                 "该素材禁止裁剪/调色/加字幕，需替换或取得书面许可")
                )
            else:
                findings.append(
                    ScopeFinding(m.id, "derivative", "需要二次加工", "(未声明)", "WARN",
                                 "是否允许二次加工未声明，需向甲方确认")
                )

        if lic.attribution_required is True:
            findings.append(
                ScopeFinding(m.id, "attribution", "成片署名", f"{lic.source or '（来源未填）'}", "WARN",
                             "该素材要求署名，需在片尾或说明栏标注")
            )
        elif lic.attribution_required is None:
            findings.append(
                ScopeFinding(m.id, "attribution", "-", "(未声明)", "WARN", "署名要求未声明")
            )

        if not m.exists():
            findings.append(
                ScopeFinding(m.id, "file", m.path, "-", "FAIL", "素材文件不存在")
            )
        else:
            findings.append(
                ScopeFinding(m.id, "file", m.path, "-", "PASS", f"sha256={m.sha256()[:16]}…")
            )

    return findings
