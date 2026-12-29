"""Cloudflare GraphQL Analytics adapter for admin traffic reporting."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

_CLOUDFLARE_GRAPHQL_URL = "https://api.cloudflare.com/client/v4/graphql"
_QUERY = """
query($zoneTag: String!, $start: Date!, $end: Date!, $limit: Int!) {
  viewer {
    zones(filter: {zoneTag: $zoneTag}) {
      httpRequests1dGroups(
        limit: $limit
        filter: {date_geq: $start, date_leq: $end}
        orderBy: [date_ASC]
      ) {
        dimensions {
          date
        }
        sum {
          requests
          pageViews
          bytes
        }
        uniq {
          uniques
        }
      }
    }
  }
}
"""


def _sanitize_error(message: str, token: str) -> str:
    if token and token in message:
        return message.replace(token, "[redacted]")
    return message


def fetch_cloudflare_traffic(days: int = 7) -> dict[str, Any]:
    """Fetch daily Cloudflare zone traffic metrics via GraphQL Analytics API."""
    days = max(1, min(30, days))
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    zone_id = os.getenv("CLOUDFLARE_ZONE_ID", "").strip()

    if not token or not zone_id:
        return {
            "configured": False,
            "message": "Set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID to query Cloudflare Analytics.",
            "requests": 0,
            "page_views": 0,
            "bytes": 0,
            "unique_visitors": 0,
            "daily": [],
        }

    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=days - 1)
    variables = {
        "zoneTag": zone_id,
        "start": start_date.isoformat(),
        "end": end_date.isoformat(),
        "limit": days,
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                _CLOUDFLARE_GRAPHQL_URL,
                headers=headers,
                json={"query": _QUERY, "variables": variables},
            )
            resp.raise_for_status()
            payload = resp.json()
    except httpx.HTTPStatusError as exc:
        msg = _sanitize_error(f"Cloudflare API returned HTTP {exc.response.status_code}.", token)
        return {
            "configured": True,
            "error": msg,
            "requests": 0,
            "page_views": 0,
            "bytes": 0,
            "unique_visitors": 0,
            "daily": [],
        }
    except (httpx.HTTPError, ValueError) as exc:
        msg = _sanitize_error(f"Cloudflare request failed ({exc.__class__.__name__}).", token)
        return {
            "configured": True,
            "error": msg,
            "requests": 0,
            "page_views": 0,
            "bytes": 0,
            "unique_visitors": 0,
            "daily": [],
        }

    errors = payload.get("errors") if isinstance(payload, dict) else None
    if errors:
        first_msg = errors[0].get("message", "GraphQL error") if isinstance(errors[0], dict) else str(errors[0])
        return {
            "configured": True,
            "error": _sanitize_error(str(first_msg), token),
            "requests": 0,
            "page_views": 0,
            "bytes": 0,
            "unique_visitors": 0,
            "daily": [],
        }

    zones = ((payload.get("data") or {}).get("viewer") or {}).get("zones") or []
    groups = zones[0].get("httpRequests1dGroups") if zones and isinstance(zones[0], dict) else []
    if not isinstance(groups, list):
        groups = []

    daily: list[dict[str, Any]] = []
    total_requests = 0
    total_page_views = 0
    total_bytes = 0
    total_uniques = 0

    for item in groups:
        if not isinstance(item, dict):
            continue
        dims = item.get("dimensions") or {}
        sums = item.get("sum") or {}
        uniq = item.get("uniq") or {}
        req_count = int(sums.get("requests") or 0)
        pv_count = int(sums.get("pageViews") or 0)
        byte_count = int(sums.get("bytes") or 0)
        uniq_count = int(uniq.get("uniques") or 0)
        total_requests += req_count
        total_page_views += pv_count
        total_bytes += byte_count
        total_uniques += uniq_count
        daily.append(
            {
                "date": str(dims.get("date") or ""),
                "requests": req_count,
                "page_views": pv_count,
                "bytes": byte_count,
                "unique_visitors": uniq_count,
            }
        )

    return {
        "configured": True,
        "message": "",
        "requests": total_requests,
        "page_views": total_page_views,
        "bytes": total_bytes,
        "unique_visitors": total_uniques,
        "daily": daily,
    }
