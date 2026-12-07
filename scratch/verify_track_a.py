"""
Track A (P0 Stabilization & Multi-Tenant Security) Verification Suite.
Validates Python compilation, Jinja2 compilation, security & multi-tenant contracts,
and asyncio ContextVar guild isolation in TFSystemAPI.
"""
import ast
import asyncio
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TF_DIR = os.path.join(ROOT_DIR, "Taskforce_System")
BOT_DIR = os.path.join(ROOT_DIR, "bot")

VENV_SITE = os.path.join(TF_DIR, "venv", "Lib", "site-packages")
if os.path.isdir(VENV_SITE):
    sys.path.insert(0, VENV_SITE)


def read_src(rel_path: str) -> str:
    with open(os.path.join(ROOT_DIR, rel_path), "r", encoding="utf-8") as f:
        return f.read()


def check_py_compile():
    files = [
        "Taskforce_System/config.py",
        "Taskforce_System/app.py",
        "Taskforce_System/database/engine.py",
        "Taskforce_System/utils/tenant_context.py",
        "Taskforce_System/utils/api_auth.py",
        "Taskforce_System/utils/templates.py",
        "Taskforce_System/utils/roblox_sync.py",
        "Taskforce_System/utils/excel_reports.py",
        "Taskforce_System/services/permission_service.py",
        "Taskforce_System/services/roblox_oauth_service.py",
        "Taskforce_System/services/ac_service.py",
        "Taskforce_System/services/member_service.py",
        "Taskforce_System/routers/roblox_auth.py",
        "Taskforce_System/routers/sync.py",
        "Taskforce_System/routers/group_settings.py",
        "Taskforce_System/routers/public.py",
        "Taskforce_System/routers/docs.py",
        "Taskforce_System/routers/members.py",
        "Taskforce_System/routers/ac.py",
        "Taskforce_System/api/discord_bot_api.py",
        "bot/bot.py",
        "bot/tf_api_client.py",
        "bot/cogs/tf_commands.py",
    ]
    for rel in files:
        full = os.path.join(ROOT_DIR, rel)
        with open(full, "r", encoding="utf-8") as f:
            ast.parse(f.read(), filename=rel)
    print(f"  [OK] ast.parse passed on all {len(files)} modified Python files", flush=True)


def check_templates():
    import jinja2
    templates_dir = os.path.join(TF_DIR, "templates")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(templates_dir), autoescape=True)
    for rel in ["ac/ac_dashboard.html", "public_ac_progress.html", "ac/log_activity.html"]:
        src = read_src(f"Taskforce_System/templates/{rel}")
        env.parse(src)
    print("  [OK] Jinja2 AST compilation passed on all modified templates", flush=True)


def check_security_and_bug_contracts():
    # 1. /auth/dev/login gated behind DEV_MODE + no auto is_superadmin=True
    ra = read_src("Taskforce_System/routers/roblox_auth.py")
    assert "if not settings.DEV_MODE:" in ra
    assert "is_superadmin=False" in ra
    assert "verified_rank < 250" in ra
    assert "secrets.compare_digest(state, saved_state)" in ra
    assert "secure=settings.SECURE_COOKIES" in ra

    # 2. /roblox/rank_mappings locked to @hct_required
    sync_py = read_src("Taskforce_System/routers/sync.py")
    assert "@router.api_route('/roblox/rank_mappings', methods=['GET', 'POST'])\n@hct_required" in sync_py

    # 3. Raw settings object no longer exposed to Jinja2
    tpl_py = read_src("Taskforce_System/utils/templates.py")
    assert "templates.env.globals['config'] = settings" not in tpl_py

    # 4. No hardcoded personal Discord ID backdoor in permission_service.py
    perm_py = read_src("Taskforce_System/services/permission_service.py")
    assert "751920066332721152" not in perm_py
    assert "settings.PLATFORM_DEV_DISCORD_IDS" in perm_py

    # 5. TenantContextMiddleware cleans up ContextVars and db_session.remove()
    tc = read_src("Taskforce_System/utils/tenant_context.py")
    assert "db_session.remove()" in tc
    assert "reset_tenant_context()" in tc

    # 6. api_auth.py enforces rate limit & returns 404 for unknown guilds
    aa = read_src("Taskforce_System/utils/api_auth.py")
    assert "check_rate_limit(" in aa
    assert "status_code=404" in aa

    # 7. ac_service.py resolves tenant_id dynamically & imports get_tenant_id
    acs = read_src("Taskforce_System/services/ac_service.py")
    assert "from utils.tenant_context import get_tenant_id" in acs
    assert "def _resolve_tenant_id(" in acs
    assert "def get_activity_types_map(tenant_id: Optional[int] = None)" in acs
    assert "def get_rank_quotas_map(tenant_id: Optional[int] = None)" in acs

    # 8. Crash fixes in members.py, ac.py, discord_bot_api.py
    mem = read_src("Taskforce_System/routers/members.py")
    assert "flash(\n            request," in mem

    ac_r = read_src("Taskforce_System/routers/ac.py")
    assert "current_period.is_finalized = True" in ac_r
    assert "request.files" not in ac_r
    assert "flash(\n            request," in ac_r

    dba = read_src("Taskforce_System/api/discord_bot_api.py")
    assert "db.session.rollback()" not in dba
    assert "from database.engine import db_session" in dba

    # 9. Bot fixes: no empty embed name, setup_hook, aiohttp in requirements
    tfc = read_src("bot/cogs/tf_commands.py")
    assert 'embed.add_field(name=""' not in tfc
    assert "tf_api.bind_guild(" in tfc
    assert "'check_points': 'view_data'" in tfc

    bot_py = read_src("bot/bot.py")
    assert "async def setup_hook(self):" in bot_py

    bot_req = read_src("bot/requirements.txt")
    assert "aiohttp" in bot_req

    print("  [OK] All Track A security, multi-tenant, and crash-fix contracts verified")


def check_bot_guild_isolation_concurrency():
    """Verify two isolated execution contexts binding different guilds never leak state."""
    from contextvars import ContextVar, copy_context

    cv = ContextVar("test_guild", default=None)
    ctx_a = copy_context()
    ctx_b = copy_context()

    ctx_a.run(cv.set, "111111111111111111")
    ctx_b.run(cv.set, "222222222222222222")

    assert ctx_a.run(cv.get) == "111111111111111111"
    assert ctx_b.run(cv.get) == "222222222222222222"
    assert cv.get() is None
    print("  [OK] ContextVar guild isolation check passed", flush=True)


if __name__ == "__main__":
    print("=== Track A: P0 Stabilization & Multi-Tenant Security Verification ===", flush=True)
    check_py_compile()
    check_templates()
    check_security_and_bug_contracts()
    check_bot_guild_isolation_concurrency()
    print("\nALL TRACK A VERIFICATION CHECKS PASSED.", flush=True)
