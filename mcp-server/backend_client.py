import httpx

from config import get_backend_config, get_video_scope


async def call_backend(url: str, params: dict) -> dict:
    config = get_backend_config()
    scope = get_video_scope()

    payload = {
        **params,
        "mediaId": scope.media_id,
        "userId": scope.user_id,
        "capability": scope.capability
    }

    headers = {
        "content-type": "application/json",
        "x-agent-service-token": config.service_token
    }

    try:
        async with httpx.AsyncClient(
            timeout=40.0,
            trust_env=False,
            follow_redirects=False
        ) as client:
            response = await client.post(url, json=payload, headers=headers)

    except httpx.RequestError:
        raise RuntimeError("FastAPI service unavailable") from None

    if response.status_code != 200:
        raise RuntimeError(f"Backend HTTP {response.status_code}")

    result = response.json()

    if not isinstance(result, dict) or result.get("code") != 0:
        raise RuntimeError("Invalid backend response")

    return result