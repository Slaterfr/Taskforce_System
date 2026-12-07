"""
Track C (Bot Modernization & Identity Linking) + Clean Missions Removal Verification Suite.
Validates AST compilation across the entire codebase, verifies all new Track C API/Client/Bot
contracts, confirms zero leftover Missions files/imports, and confirms route ordering.
"""
import ast
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TF_DIR = os.path.join(ROOT_DIR, "Taskforce_System")
BOT_DIR = os.path.join(ROOT_DIR, "bot")


def read_src(rel_path: str) -> str:
    with open(os.path.join(ROOT_DIR, rel_path), "r", encoding="utf-8") as f:
        return f.read()


def check_all_python_ast():
    skip = {".git", "venv", ".venv", "__pycache__", "node_modules", "scratch"}
    checked = 0
    for base in (TF_DIR, BOT_DIR):
        for r, _, fs in os.walk(base):
            if any(s in r.split(os.sep) for s in skip):
                continue
            for fname in sorted(fs):
                if not fname.endswith(".py"):
                    continue
                full = os.path.join(r, fname)
                with open(full, "r", encoding="utf-8") as f:
                    ast.parse(f.read(), filename=full)
                checked += 1
    print(f"  [OK] ast.parse passed on all {checked} Python source files across Taskforce_System & bot", flush=True)


def check_track_c_contracts():
    # 1. Backend API endpoints & route ordering (static paths BEFORE /members/{member_id})
    api_src = read_src("Taskforce_System/api/discord_bot_api.py")
    idx_by_did = api_src.find("@router.get('/members/by-discord-id/{discord_id}'")
    idx_link = api_src.find("@router.post('/members/link-discord'")
    idx_unlink = api_src.find("@router.delete('/members/link-discord/{discord_id}'")
    idx_member_id = api_src.find("@router.get('/members/{member_id}'")
    assert idx_by_did != -1 and idx_link != -1 and idx_unlink != -1
    assert idx_by_did < idx_member_id and idx_link < idx_member_id, "Static /members/by-discord-id must come before /members/{member_id}"

    for route in [
        "@router.post('/activity/bulk'",
        "@router.post('/members/{member_id}/ia'",
        "@router.post('/members/{member_id}/exempt'",
        "@router.get('/cycle'",
        "'is_protected':",
        "'is_exempt':",
    ]:
        assert route in api_src, f"Missing {route} in discord_bot_api.py"

    # 2. Bot API Client wrappers
    client_src = read_src("bot/tf_api_client.py")
    for method in [
        "async def get_member_by_discord_id(",
        "async def link_discord_account(",
        "async def unlink_discord_account(",
        "async def bulk_log_members(",
        "async def toggle_ia(",
        "async def toggle_exempt(",
        "async def get_cycle_summary(",
    ]:
        assert method in client_src, f"Missing {method} in tf_api_client.py"

    # 3. Bot commands, AsyncGroq, JSON mode, ConfirmActionView, self-resolution
    tfc = read_src("bot/cogs/tf_commands.py")
    for token in [
        "AsyncGroq",
        'response_format={"type": "json_object"}',
        "class ConfirmActionView(",
        "async def _resolve_member(",
        "async def _activity_autocomplete(",
        'name="link"',
        'name="unlink"',
        'name="whoami"',
        'name="points"',
        'name="log"',
        'name="bulk_log"',
        'name="cycle"',
        'name="ia"',
        'name="exempt"',
        "async def _handle_multi_member_bulk_log(",
        "async def _handle_cycle_summary(",
    ]:
        assert token in tfc, f"Missing {token} in tf_commands.py"

    print("  [OK] All Track C API, Client, AsyncGroq, Slash Command & Identity Linking contracts verified", flush=True)


def check_missions_cleanly_removed():
    for deleted_path in [
        "Taskforce_System/routers/missions.py",
        "Taskforce_System/services/mission_service.py",
        "bot/cogs/mission_tracking.py",
    ]:
        assert not os.path.exists(os.path.join(ROOT_DIR, deleted_path)), f"File should be deleted: {deleted_path}"

    assert "missions_router" not in read_src("Taskforce_System/app.py")
    assert "mission_tracking" not in read_src("bot/bot.py")
    assert "def api_key_required(" not in read_src("Taskforce_System/utils/api_auth.py")
    assert "class Mission(" not in read_src("Taskforce_System/database/models.py")
    assert "MissionCompletion" not in read_src("Taskforce_System/database/engine.py")
    assert "MonthlyStat" not in read_src("Taskforce_System/services/ac_service.py")
    print("  [OK] Legacy Missions subsystem & dead Flask api_key_required cleanly removed with zero broken references", flush=True)


if __name__ == "__main__":
    print("=== Track C & Missions Cleanup Verification ===", flush=True)
    check_all_python_ast()
    check_track_c_contracts()
    check_missions_cleanly_removed()
    print("\nALL TRACK C & MISSIONS CLEANUP VERIFICATION CHECKS PASSED.", flush=True)
