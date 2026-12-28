"""代码结构分类回归：新分类路径与旧 shim 路径必须是同一模块对象。"""
import importlib
import sys

sys.path.insert(0, "backend")

CATEGORIES = {
    "core": "kernel kernel_deep llm llm_egress tool_registry",
    "employees": "roles job_catalog skill_packs employee_exam employee_growth learning",
    "governance": "identity approvals billing_engine extensibility",
    "platform": "store persistence_ext state_support wiring observability",
    "channels": "channel open_api open_api_routes",
    "knowledge": "knowledge_hub integrations",
    "eval": "evalkit eval_run release_gate replay roundtable",
    "collab": "collaboration device_scheduler template_market value_batch chief",
}


def test_classified_modules_alias_legacy_shims():
    count = 0
    for cat, mods in CATEGORIES.items():
        for mod in mods.split():
            new = importlib.import_module(f"app.{cat}.{mod}")
            old = importlib.import_module(f"app.{mod}")
            assert old is new, f"{mod}: shim 与分类模块不是同一对象"
            count += 1
    assert count == 35
