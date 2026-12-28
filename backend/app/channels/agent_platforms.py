"""StaffOS 国内外 Agent 平台接入注册表（行业扩大3，2026-12-28）。

为什么：雇主要求数字员工接入国内外各个 Agent 平台，参考 cc-switch
（farion1231/cc-switch）多供应商切换——Claude Code/Codex/Gemini CLI
等工具各有配置格式，cc-switch 用「供应商预设 + 一键切换 + 本地路由
格式转换/故障转移」统一管理。StaffOS 借其模式做服务端注册表：
平台登记 × 供应商档案 × 切换 × 模型路由，不改写用户本机配置文件
（那是桌面端职责），不引入其代码。

诚实状态（禁止冒充已接入）：
- connected：仅内置规则编排（真在跑）；
- configured_unverified：相关 env 已配置，但未做实连验证；
- planned：未配置/未接入，真连适配逐平台进优化池。
密钥只报 env 变量名与是否已配，绝不回显值（密钥卫生铁律）。

治理不变：外部平台的工具调用仍须回调能力授予网关，登记红线与
extensibility 同口径（永不授权/绕网关/通配权限一律拒）。
切换/路由/自定义/审计存统一 module_state 仓（圆桌地基批），重启不丢。
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.employees.job_catalog import NEVER_GRANTED

KINDS = ("coding_cli", "agent_platform", "model_provider")
REGIONS = ("intl", "cn", "builtin")
ACCESS = ("builtin", "cli_subprocess", "sdk", "http_api", "openai_compatible")
TASK_TYPES = ("coding", "reasoning", "fast", "cheap", "chinese", "long_context", "general")
_SLUG = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_FORBIDDEN = frozenset({"bypass_gateway", "disable_approval", "auto_send",
                        "money_execute", "grant_self", "disable_audit"})


class PlatformError(ValueError):
    """注册表业务错误（API 层映射 400/404）。"""


@dataclass
class ProviderProfile:
    """供应商档案（cc-switch preset 模式）：官方/中转/自托管可切换。"""
    id: str
    name: str
    kind: str = "official"          # official / relay / self_hosted / custom
    base_url: str = ""              # 非密钥，可展示；空=官方默认
    api_key_env: str = ""           # 只记 env 名，不存值
    models: list[str] = field(default_factory=list)

    def to_dict(self, env: dict | None = None) -> dict:
        env = os.environ if env is None else env
        return {"id": self.id, "name": self.name, "kind": self.kind,
                "base_url": self.base_url, "api_key_env": self.api_key_env,
                "key_configured": bool(self.api_key_env and env.get(self.api_key_env)),
                "models": list(self.models)}


@dataclass
class AgentPlatform:
    id: str
    name: str
    vendor: str
    region: str                     # intl / cn / builtin
    kind: str                       # coding_cli / agent_platform / model_provider
    access: str                     # 接入方式
    auth_envs: list[str] = field(default_factory=list)
    default_models: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    license_note: str = ""
    builtin: bool = False
    providers: list[ProviderProfile] = field(default_factory=list)
    active_provider: str = ""

    def status(self, env: dict | None = None) -> str:
        if self.builtin:
            return "connected"
        env = os.environ if env is None else env
        configured = any(env.get(e) for e in self.auth_envs) or any(
            p.api_key_env and env.get(p.api_key_env) for p in self.providers)
        return "configured_unverified" if configured else "planned"

    def to_dict(self, env: dict | None = None) -> dict:
        return {
            "id": self.id, "name": self.name, "vendor": self.vendor,
            "region": self.region, "kind": self.kind, "access": self.access,
            "status": self.status(env),
            "auth_envs": [{"name": e, "configured": bool((os.environ if env is None else env).get(e))}
                          for e in self.auth_envs],
            "default_models": list(self.default_models),
            "capabilities": list(self.capabilities),
            "license_note": self.license_note,
            "gateway_callback_required": True,
            "active_provider": self.active_provider,
            "providers": [p.to_dict(env) for p in self.providers],
        }


def _p(pid, name, vendor, region, kind, access, envs, models, caps, lic=""):
    providers = [ProviderProfile("official", f"{name} 官方", "official",
                                 api_key_env=envs[0] if envs else "", models=models)]
    if access in ("cli_subprocess", "openai_compatible", "http_api"):
        # cc-switch universal provider 模式：中转/自托管档案可切换
        providers.append(ProviderProfile(
            "relay", "第三方中转（自填 base_url）", "relay",
            api_key_env=f"STAFFOS_{pid.upper().replace('-', '_')}_RELAY_KEY"))
        providers.append(ProviderProfile(
            "self-hosted", "自托管端点", "self_hosted",
            api_key_env=f"STAFFOS_{pid.upper().replace('-', '_')}_SELF_KEY"))
    return AgentPlatform(pid, name, vendor, region, kind, access, envs,
                         models, caps, lic, providers=providers,
                         active_provider="official")


def seed_platforms() -> list[AgentPlatform]:
    """国内外平台种子：登记即诚实 planned，env 配了才 configured_unverified。"""
    builtin = AgentPlatform(
        "staffos-self", "StaffOS 规则编排内核", "StaffOS", "builtin",
        "agent_platform", "builtin", [], [],
        ["gateway_callback", "employee_isolation"], builtin=True,
        providers=[ProviderProfile("official", "内置", "official")],
        active_provider="official")
    return [builtin,
        # 国际 coding CLI（cc-switch 管理面同款工具集）
        _p("claude-code", "Claude Code", "Anthropic", "intl", "coding_cli",
           "cli_subprocess", ["ANTHROPIC_API_KEY"], ["claude-sonnet", "claude-opus"],
           ["coding", "reasoning", "long_context"], "专有，接入核商业条款"),
        _p("codex", "Codex", "OpenAI", "intl", "coding_cli",
           "cli_subprocess", ["OPENAI_API_KEY"], ["gpt-codex"], ["coding", "reasoning"]),
        _p("gemini-cli", "Gemini CLI", "Google", "intl", "coding_cli",
           "cli_subprocess", ["GEMINI_API_KEY"], ["gemini-pro", "gemini-flash"],
           ["coding", "long_context", "fast"]),
        _p("opencode", "OpenCode", "OpenCode", "intl", "coding_cli",
           "http_api", ["OPENCODE_API_KEY"], [], ["coding"], "开源，接入核许可证"),
        _p("pi", "Pi", "Pi", "intl", "coding_cli",
           "sdk", ["PI_API_KEY"], [], ["coding"], "开源，接入核许可证"),
        _p("hermes", "Hermes Agent", "Nous Research", "intl", "agent_platform",
           "sdk", ["HERMES_API_KEY"], [], ["general", "reasoning"], "开源，接入核许可证"),
        _p("dify", "Dify", "LangGenius", "intl", "agent_platform",
           "http_api", ["DIFY_API_KEY"], [], ["general", "chinese"], "开源版许可证接入前核"),
        _p("coze", "Coze（扣子国际版）", "ByteDance", "intl", "agent_platform",
           "http_api", ["COZE_API_KEY"], [], ["general", "chinese"]),
        # 国内平台与模型供应商
        _p("deepseek", "DeepSeek", "深度求索", "cn", "model_provider",
           "openai_compatible", ["DEEPSEEK_API_KEY"], ["deepseek-chat", "deepseek-reasoner"],
           ["reasoning", "cheap", "chinese", "coding"]),
        _p("qwen", "通义千问 Qwen", "阿里云", "cn", "model_provider",
           "openai_compatible", ["DASHSCOPE_API_KEY"], ["qwen-max", "qwen-plus", "qwen-coder"],
           ["chinese", "coding", "long_context"]),
        _p("doubao", "豆包 Doubao", "火山引擎", "cn", "model_provider",
           "openai_compatible", ["ARK_API_KEY"], ["doubao-pro", "doubao-lite"],
           ["chinese", "fast", "cheap"]),
        _p("coze-cn", "扣子 Coze（国内版）", "字节跳动", "cn", "agent_platform",
           "http_api", ["COZE_CN_API_KEY"], [], ["general", "chinese"]),
        _p("glm", "智谱 GLM", "智谱 AI", "cn", "model_provider",
           "openai_compatible", ["ZHIPU_API_KEY"], ["glm-4-plus", "glm-4-flash"],
           ["chinese", "reasoning", "fast"]),
        _p("kimi", "Kimi", "月之暗面", "cn", "model_provider",
           "openai_compatible", ["MOONSHOT_API_KEY"], ["kimi-k2", "moonshot-long"],
           ["long_context", "chinese", "coding"]),
        _p("minimax", "MiniMax", "MiniMax", "cn", "model_provider",
           "openai_compatible", ["MINIMAX_API_KEY"], ["minimax-text"], ["chinese", "general"]),
        _p("qoder", "Qoder CLI", "阿里云", "cn", "coding_cli",
           "cli_subprocess", ["QODER_PERSONAL_ACCESS_TOKEN"], ["qoder-ultra"],
           ["coding", "chinese"]),
    ]


# 模型路由默认规则：任务类型 → 有序候选（故障转移顺序），默认·待确认
DEFAULT_ROUTING: dict[str, list[str]] = {
    "coding": ["claude-code", "codex", "qoder", "opencode", "deepseek", "qwen"],
    "reasoning": ["claude-code", "deepseek", "codex", "glm"],
    "fast": ["gemini-cli", "doubao", "glm", "qwen"],
    "cheap": ["deepseek", "doubao", "qwen", "glm"],
    "chinese": ["qwen", "doubao", "deepseek", "glm", "kimi"],
    "long_context": ["kimi", "gemini-cli", "qwen", "claude-code"],
    "general": ["dify", "coze-cn", "hermes", "qwen", "doubao"],
}


class AgentPlatformRegistry:
    """平台注册表：登记/切换/路由/审计，线程安全。

    persistent=True（全局实例）时状态存统一 module_state 仓重启不丢；
    单元测试直构实例不落盘，避免污染主 STATE。
    """

    def __init__(self, platforms: list[AgentPlatform] | None = None,
                 persistent: bool = False):
        self._lock = threading.RLock()
        self._persistent = persistent
        self._custom_specs: list[dict] = []
        self._platforms = {p.id: p for p in (platforms or seed_platforms())}
        self._routing = {k: list(v) for k, v in DEFAULT_ROUTING.items()}
        self._audit: list[dict] = []

    # ---- 统一持久化（module_state 仓，懒回填） ----
    def _hydrate(self) -> None:
        if not self._persistent:
            return
        from app.platform import persistence_ext as px
        snap = px.load_module("agent_platforms")
        if snap is None:
            return
        with self._lock:
            self._platforms = {p.id: p for p in seed_platforms()}
            self._custom_specs = []
            for spec in snap.get("custom_specs") or []:
                try:
                    plat = self._make_custom(spec)
                except Exception:
                    continue  # 坏快照跳过该条，不拖垮启动
                self._platforms[plat.id] = plat
                self._custom_specs.append(spec)
            for pid, provider in (snap.get("active_providers") or {}).items():
                plat = self._platforms.get(pid)
                if plat and provider in {x.id for x in plat.providers}:
                    plat.active_provider = provider
            routing = snap.get("routing") or {}
            self._routing = {k: [c for c in routing.get(k, v) if c in self._platforms]
                             for k, v in DEFAULT_ROUTING.items()}
            self._audit = list(snap.get("audit") or [])

    def _persist(self) -> None:
        if not self._persistent:
            return
        from app.platform import persistence_ext as px
        px.write_module("agent_platforms", {
            "active_providers": {p.id: p.active_provider
                                 for p in self._platforms.values()},
            "routing": {k: list(v) for k, v in self._routing.items()},
            "custom_specs": list(self._custom_specs),
            "audit": list(self._audit)}, save=True)

    @staticmethod
    def _make_custom(spec: dict) -> AgentPlatform:
        return _p(str(spec["id"]), str(spec.get("name") or spec["id"]),
                  str(spec.get("vendor") or ""), spec["region"], spec["kind"],
                  spec["access"],
                  [str(e) for e in (spec.get("auth_envs") or [])],
                  list(spec.get("default_models") or []),
                  list(spec.get("capabilities") or []),
                  str(spec.get("license_note") or ""))

    def _log(self, action: str, **kw: Any) -> None:
        self._audit.append({"ts": time.time(), "action": action, **kw})

    def list(self, region: str = "", kind: str = "", status: str = "",
             env: dict | None = None) -> list[dict]:
        self._hydrate()
        out = []
        for p in self._platforms.values():
            d = p.to_dict(env)
            if region and d["region"] != region:
                continue
            if kind and d["kind"] != kind:
                continue
            if status and d["status"] != status:
                continue
            out.append(d)
        return out

    def get(self, platform_id: str) -> AgentPlatform:
        self._hydrate()
        p = self._platforms.get(platform_id)
        if p is None:
            raise PlatformError(f"平台不存在：{platform_id}")
        return p

    def stats(self, env: dict | None = None) -> dict:
        self._hydrate()
        by_status: dict[str, int] = {}
        by_region: dict[str, int] = {}
        for p in self._platforms.values():
            by_status[p.status(env)] = by_status.get(p.status(env), 0) + 1
            by_region[p.region] = by_region.get(p.region, 0) + 1
        return {"total": len(self._platforms), "by_status": by_status,
                "by_region": by_region,
                "note": "connected 仅内置；configured_unverified=env 已配未实连；planned=未接入"}

    def switch_provider(self, platform_id: str, provider_id: str,
                        actor: str = "employer") -> dict:
        self._hydrate()
        with self._lock:
            p = self.get(platform_id)
            if provider_id not in {x.id for x in p.providers}:
                raise PlatformError(f"供应商不存在：{platform_id}/{provider_id}")
            old = p.active_provider
            p.active_provider = provider_id
            self._log("switch_provider", platform=platform_id,
                      **{"from": old, "to": provider_id, "actor": actor})
            result = {"platform": platform_id, "from": old, "to": provider_id,
                      "status": p.status(),
                      "note": "切换只改登记选择；未实连验证前不标 connected"}
        self._persist()
        return result

    def register_custom(self, spec: dict) -> dict:
        """自定义平台登记：红线与 extensibility 同口径，登记后 planned。"""
        self._hydrate()
        pid = str(spec.get("id", ""))
        caps = list(spec.get("capabilities") or [])
        tools = list(spec.get("requested_tools") or [])
        perms = list(spec.get("permissions") or [])
        violations = []
        if not _SLUG.match(pid):
            violations.append("id 须为小写 slug")
        if pid in self._platforms:
            violations.append("id 已存在")
        if spec.get("kind") not in KINDS:
            violations.append(f"kind 须为 {KINDS}")
        if spec.get("region") not in ("intl", "cn"):
            violations.append("region 须为 intl/cn")
        if spec.get("access") not in ACCESS[1:]:
            violations.append(f"access 须为 {ACCESS[1:]}")
        if set(tools) & set(NEVER_GRANTED):
            violations.append("申请永不授权工具")
        if set(caps) & _FORBIDDEN:
            violations.append("声明禁止能力（绕网关/免审批/自动外发等）")
        if "*" in perms or "admin" in perms:
            violations.append("通配/admin 权限禁止，须逐项声明")
        if "gateway_callback" not in caps:
            violations.append("必须声明 gateway_callback（工具回调授予网关）")
        if violations:
            raise PlatformError("登记被拒：" + "；".join(violations))
        p = self._make_custom(spec)
        with self._lock:
            self._platforms[pid] = p
            self._custom_specs.append(dict(spec))
            self._log("register_custom", platform=pid)
        self._persist()
        return p.to_dict()

    def routing_rules(self) -> dict:
        self._hydrate()
        return {k: list(v) for k, v in self._routing.items()}

    def set_routing_rule(self, task_type: str, candidates: list[str]) -> dict:
        self._hydrate()
        if task_type not in TASK_TYPES:
            raise PlatformError(f"task_type 须为 {TASK_TYPES}")
        unknown = [c for c in candidates if c not in self._platforms]
        if unknown:
            raise PlatformError(f"未知平台：{unknown}")
        with self._lock:
            self._routing[task_type] = list(candidates)
            self._log("set_routing_rule", task_type=task_type, candidates=list(candidates))
        self._persist()
        return {"task_type": task_type, "candidates": list(candidates)}

    def route(self, task_type: str = "general", env: dict | None = None) -> dict:
        self._hydrate()
        """模型路由：按候选顺序选首个可用（connected/configured），
        皆不可用降级内置并标注，故障转移顺序如实返回。"""
        if task_type not in TASK_TYPES:
            raise PlatformError(f"task_type 须为 {TASK_TYPES}")
        chain = []
        for pid in self._routing.get(task_type, []):
            p = self._platforms.get(pid)
            if p is None:
                continue
            st = p.status(env)
            chain.append({"platform": pid, "status": st,
                          "provider": p.active_provider,
                          "model": p.default_models[0] if p.default_models else ""})
            if st in ("connected", "configured_unverified"):
                return {"task_type": task_type, "selected": chain[-1],
                        "degraded": False, "failover_chain": chain,
                        "note": "configured_unverified 未实连验证，调用失败按链转移"}
        return {"task_type": task_type,
                "selected": {"platform": "staffos-self", "status": "connected",
                             "provider": "official", "model": ""},
                "degraded": True, "failover_chain": chain,
                "note": "外部平台均未配置/未接入，降级内置规则编排"}

    def audit(self) -> list[dict]:
        self._hydrate()
        return list(self._audit)


registry = AgentPlatformRegistry(persistent=True)
router = APIRouter(prefix="/api/agent-platforms", tags=["agent-platforms"])


@router.get("")
def list_platforms(region: str = "", kind: str = "", status: str = ""):
    return {"platforms": registry.list(region, kind, status)}


@router.get("/stats")
def platform_stats():
    return registry.stats()


@router.get("/routing-rules")
def get_routing_rules():
    return {"rules": registry.routing_rules(), "task_types": list(TASK_TYPES)}


@router.put("/routing-rules/{task_type}")
def put_routing_rule(task_type: str, body: dict = Body(...)):
    try:
        return registry.set_routing_rule(task_type, list(body.get("candidates") or []))
    except PlatformError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/route")
def route_model(body: dict = Body(...)):
    try:
        return registry.route(str(body.get("task_type") or "general"))
    except PlatformError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/audit")
def platform_audit():
    return {"audit": registry.audit()}


@router.post("/register")
def register_platform(body: dict = Body(...)):
    try:
        return registry.register_custom(body)
    except PlatformError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{platform_id}")
def get_platform(platform_id: str):
    try:
        return registry.get(platform_id).to_dict()
    except PlatformError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/{platform_id}/switch-provider")
def switch_provider(platform_id: str, body: dict = Body(...)):
    try:
        return registry.switch_provider(
            platform_id, str(body.get("provider_id") or ""),
            str(body.get("actor") or "employer"))
    except PlatformError as e:
        code = 404 if "平台不存在" in str(e) else 400
        raise HTTPException(code, str(e)) from e
