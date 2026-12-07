import logging
logger = logging.getLogger(__name__)
from config import settings
"""
API Authentication and Authorization Module
Handles Discord bot API authentication, rate limiting, and permission checking
"""

from functools import wraps
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from datetime import datetime, timedelta
from collections import defaultdict
import hashlib
import time

# Simple in-memory rate limiting (use Redis in production for distributed systems)
_rate_limit_storage = defaultdict(list)

async def verify_api_key(request: Request):
    """
    FastAPI dependency to verify the API key from the Authorization header.
    Raises HTTPException(401) if the key is missing or invalid.
    """
    auth_header = request.headers.get('Authorization', '')
    
    if not auth_header or not auth_header.startswith('Bearer '):
        raise HTTPException(status_code=401, detail='Authorization header with Bearer token is required')
    
    api_key = auth_header[7:]
    configured_key = getattr(settings, 'DISCORD_BOT_API_KEY', None)
    
    if not configured_key:
        logger.error("DISCORD_BOT_API_KEY not configured in environment")
        raise HTTPException(status_code=500, detail='API key not configured on server')
    
    if len(api_key) != len(configured_key) or hashlib.sha256(api_key.encode()).digest() != hashlib.sha256(configured_key.encode()).digest():
        logger.warning(f"Invalid API key attempt from {request.client.host if request.client else 'unknown'}")
        raise HTTPException(status_code=401, detail='Invalid API key')

    # Enforce per-client rate limiting
    client_id = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    max_req = getattr(settings, 'API_RATE_LIMIT', 100)
    is_allowed, rate_info = check_rate_limit(client_id, max_requests=max_req, window_seconds=60)
    if not is_allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({rate_info['limit']} requests/min). Try again shortly.",
        )

    # Resolve target tenant explicitly; NEVER silently fall back to Tenant 1 for unknown external IDs
    tenant_id = None
    x_group_id = request.headers.get("X-Group-ID") or request.query_params.get("group_id")
    x_roblox_group_id = request.headers.get("X-Roblox-Group-ID") or request.query_params.get("roblox_group_id")
    x_discord_group_id = (
        request.headers.get("X-Discord-Group-ID")
        or request.headers.get("X-Discord-Guild-ID")
        or request.query_params.get("discord_group_id")
        or request.query_params.get("discord_guild_id")
    )

    if x_group_id:
        try:
            tenant_id = int(x_group_id)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid X-Group-ID header: {x_group_id}")
    elif x_roblox_group_id:
        from database.tenant_models import Group
        from database.engine import get_session
        from sqlmodel import select
        with next(get_session()) as session:
            grp = session.exec(select(Group).where(Group.roblox_group_id == str(x_roblox_group_id))).first()
            if not grp:
                raise HTTPException(status_code=404, detail=f"No registered sector found for Roblox group {x_roblox_group_id}")
            tenant_id = grp.id
    elif x_discord_group_id:
        from database.tenant_models import Group
        from database.engine import get_session
        from sqlmodel import select
        with next(get_session()) as session:
            grp = session.exec(select(Group).where(Group.discord_group_id == str(x_discord_group_id))).first()
            if not grp:
                raise HTTPException(status_code=404, detail=f"No registered sector found for Discord server {x_discord_group_id}")
            tenant_id = grp.id
    else:
        # Legacy single-tenant caller sending no tenant header
        tenant_id = 1

    from utils.tenant_context import set_tenant_context
    set_tenant_context(
        tenant_id=tenant_id,
        permissions=["view_roster", "view_ac_progress", "manage_members", "log_activity", "manage_ac", "edit_config"],
        system_role="admin"
    )


def check_rate_limit(identifier: str, max_requests: int = 100, window_seconds: int = 60) -> tuple[bool, dict]:
    """
    Check if the request is within rate limits
    
    Args:
        identifier: Unique client identifier
        max_requests: Maximum requests allowed in the window
        window_seconds: Time window in seconds
        
    Returns:
        tuple: (is_allowed, rate_limit_info)
    """
    current_time = time.time()
    window_start = current_time - window_seconds
    
    # Clean old requests
    _rate_limit_storage[identifier] = [
        req_time for req_time in _rate_limit_storage[identifier]
        if req_time > window_start
    ]
    
    # Check limit
    request_count = len(_rate_limit_storage[identifier])
    is_allowed = request_count < max_requests
    
    if is_allowed:
        _rate_limit_storage[identifier].append(current_time)
    
    rate_limit_info = {
        'limit': max_requests,
        'remaining': max(0, max_requests - request_count - (1 if is_allowed else 0)),
        'reset': int(current_time + window_seconds),
        'window': window_seconds
    }
    
    return is_allowed, rate_limit_info


def log_api_access(request: Request, endpoint: str, method: str, user_identifier: str = None, 
                   success: bool = True, response_code: int = 200):
    """
    Log API access for audit trail
    
    Args:
        request: FastAPI Request object
        endpoint: API endpoint accessed
        method: HTTP method
        user_identifier: Discord user ID or other identifier
        success: Whether the request was successful
        response_code: HTTP response code
    """
    client_ip = request.client.host if getattr(request, 'client', None) else 'unknown'
    log_message = (
        f"API Access - {method} {endpoint} | "
        f"User: {user_identifier or 'unknown'} | "
        f"Status: {response_code} | "
        f"Success: {success} | "
        f"IP: {client_ip}"
    )
    
    if success:
        logger.info(log_message)
    else:
        logger.warning(log_message)


def generate_api_key(length: int = 32) -> str:
    """
    Generate a secure random API key
    
    Args:
        length: Length of the API key
        
    Returns:
        str: Secure random API key
    """
    import secrets
    return secrets.token_urlsafe(length)


if __name__ == '__main__':
    # Generate a new API key
    print("Generated API Key:")
    print(generate_api_key())
    print("\nAdd this to your .env file:")
    print(f"DISCORD_BOT_API_KEY={generate_api_key()}")
