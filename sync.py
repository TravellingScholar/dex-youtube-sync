#!/usr/bin/env python3
"""
Dex Animation -> Notion YouTube stats sync.

Every run:
  1. Reads channel stats (subscribers, total views, video count) from the
     YouTube Data API and writes them to the "Channel Stats" database:
       - one row with Type = "Live"  (always the latest numbers)
       - one row with Type = "Daily" for today's date (used for growth charts)
  2. For every row in "Youtube Videos" that has a YouTube URL, updates
     Views, Likes and Comments.

Uses only the Python standard library, so there's nothing to install.

Required environment variables (set them as GitHub Actions secrets):
  YOUTUBE_API_KEY   - YouTube Data API v3 key
  NOTION_TOKEN      - Notion internal integration secret (starts with ntn_ or secret_)
  YT_CHANNEL_ID     - your channel ID (starts with UC...)  OR
  YT_HANDLE         - your channel handle, e.g. @DexAnimation
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

# ---- Notion IDs (already set up in your workspace) -------------------------
VIDEOS_DB_ID = os.environ.get("NOTION_VIDEOS_DB_ID", "429c9abe698a8073a22acfd47bb30530")
STATS_DB_ID = os.environ.get("NOTION_STATS_DB_ID", "429c9abe698a81a1bb00d38ee8e90835")

# Your local timezone (Singapore, UTC+8) decides what "today" is for daily rows.
LOCAL_TZ = timezone(timedelta(hours=8))

NOTION_VERSION = "2022-06-28"
YT_BASE = "https://www.googleapis.com/youtube/v3"
NOTION_BASE = "https://api.notion.com/v1"


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def http(method, url, headers=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        raise RuntimeError(f"{method} {url.split('?')[0]} failed ({e.code}): {detail}") from None


def clean(value):
    """Strip spaces, line breaks and stray quotes that sneak in when pasting secrets."""
    return (value or "").strip().strip('"').strip("'").strip()


def yt_get(path, **params):
    params["key"] = clean(os.environ["YOUTUBE_API_KEY"])
    return http("GET", f"{YT_BASE}/{path}?{urllib.parse.urlencode(params)}")


def notion(method, path, body=None):
    headers = {
        "Authorization": f"Bearer {clean(os.environ['NOTION_TOKEN'])}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }
    return http(method, f"{NOTION_BASE}/{path}", headers, body)


def notion_query_all(db_id, filter_=None):
    results, cursor = [], None
    while True:
        body = {"page_size": 100}
        if filter_:
            body["filter"] = filter_
        if cursor:
            body["start_cursor"] = cursor
        resp = notion("POST", f"databases/{db_id}/query", body)
        results.extend(resp.get("results", []))
        if not resp.get("has_more"):
            return results
        cursor = resp.get("next_cursor")


# ---------------------------------------------------------------------------
# YouTube
# ---------------------------------------------------------------------------
VIDEO_ID_PATTERNS = [
    r"youtube\.com/shorts/([A-Za-z0-9_-]{11})",
    r"youtube\.com/live/([A-Za-z0-9_-]{11})",
    r"[?&]v=([A-Za-z0-9_-]{11})",
    r"youtu\.be/([A-Za-z0-9_-]{11})",
    r"youtube\.com/embed/([A-Za-z0-9_-]{11})",
]


def extract_video_id(url):
    if not url:
        return None
    for pattern in VIDEO_ID_PATTERNS:
        m = re.search(pattern, url)
        if m:
            return m.group(1)
    return None


def get_channel_stats():
    channel_id = clean(os.environ.get("YT_CHANNEL_ID"))
    handle = clean(os.environ.get("YT_HANDLE"))
    # Accept a full channel link, a handle, or a handle link in YT_CHANNEL_ID too.
    m = re.search(r"(UC[A-Za-z0-9_-]{22})", channel_id)
    if m:
        channel_id = m.group(1)
    elif channel_id:
        h = re.search(r"@([A-Za-z0-9._-]+)", channel_id)
        handle = "@" + h.group(1) if h else channel_id
        channel_id = ""
    print(f"Looking up channel by {'ID ' + channel_id[:4] + '...' if channel_id else 'handle ' + handle}")
    if channel_id:
        resp = yt_get("channels", part="statistics,snippet", id=channel_id)
    elif handle:
        resp = yt_get("channels", part="statistics,snippet", forHandle=handle)
    else:
        raise RuntimeError("Set YT_CHANNEL_ID or YT_HANDLE")
    items = resp.get("items") or []
    if not items:
        raise RuntimeError("YouTube returned no channel - check YT_CHANNEL_ID / YT_HANDLE")
    s = items[0]["statistics"]
    return {
        "title": items[0]["snippet"]["title"],
        "subscribers": None if s.get("hiddenSubscriberCount") else int(s.get("subscriberCount", 0)),
        "views": int(s.get("viewCount", 0)),
        "videos": int(s.get("videoCount", 0)),
    }


def get_video_stats(video_ids):
    stats = {}
    ids = list(dict.fromkeys(video_ids))  # de-dupe, keep order
    for i in range(0, len(ids), 50):  # API allows 50 ids per call
        resp = yt_get("videos", part="statistics", id=",".join(ids[i:i + 50]))
        for item in resp.get("items", []):
            s = item["statistics"]
            stats[item["id"]] = {
                # likeCount / commentCount are missing when hidden or disabled
                "views": int(s["viewCount"]) if "viewCount" in s else None,
                "likes": int(s["likeCount"]) if "likeCount" in s else None,
                "comments": int(s["commentCount"]) if "commentCount" in s else None,
            }
    return stats


# ---------------------------------------------------------------------------
# Notion writes
# ---------------------------------------------------------------------------
def num(value):
    return {"number": value}


def upsert_stats_row(name, row_type, date_value, is_datetime, ch, now_iso, existing):
    props = {
        "Name": {"title": [{"text": {"content": name}}]},
        "Type": {"select": {"name": row_type}},
        "Date": {"date": {"start": date_value}},
        "Subscribers": num(ch["subscribers"]),
        "Total Views": num(ch["views"]),
        "Video Count": num(ch["videos"]),
        "Last Synced": {"date": {"start": now_iso}},
    }
    if existing:
        notion("PATCH", f"pages/{existing['id']}", {"properties": props})
    else:
        notion("POST", "pages", {"parent": {"database_id": STATS_DB_ID}, "properties": props})


def sync_channel(now):
    ch = get_channel_stats()
    now_iso = now.isoformat(timespec="seconds")
    today = now.date().isoformat()

    live_rows = notion_query_all(STATS_DB_ID, {"property": "Type", "select": {"equals": "Live"}})
    upsert_stats_row("Live", "Live", now_iso, True, ch, now_iso, live_rows[0] if live_rows else None)

    daily_rows = notion_query_all(STATS_DB_ID, {
        "and": [
            {"property": "Type", "select": {"equals": "Daily"}},
            {"property": "Date", "date": {"equals": today}},
        ]
    })
    upsert_stats_row(today, "Daily", today, False, ch, now_iso, daily_rows[0] if daily_rows else None)

    print(f"Channel '{ch['title']}': {ch['subscribers']} subs, {ch['views']} views, {ch['videos']} videos")


def sync_videos():
    rows = notion_query_all(VIDEOS_DB_ID, {"property": "URL", "url": {"is_not_empty": True}})
    row_ids = {}
    for row in rows:
        vid = extract_video_id(row["properties"].get("URL", {}).get("url"))
        if vid:
            row_ids.setdefault(vid, []).append(row["id"])
        else:
            print(f"  skipped row {row['id']}: couldn't read a video ID from its URL")

    if not row_ids:
        print("No videos with YouTube URLs yet.")
        return

    stats = get_video_stats(list(row_ids))
    for vid, page_ids in row_ids.items():
        s = stats.get(vid)
        if not s:
            print(f"  {vid}: not found on YouTube (private, deleted, or typo in URL)")
            continue
        props = {"Views": num(s["views"]), "Likes": num(s["likes"]), "Comments": num(s["comments"])}
        for page_id in page_ids:
            notion("PATCH", f"pages/{page_id}", {"properties": props})
        print(f"  {vid}: {s['views']} views, {s['likes']} likes, {s['comments']} comments")


def main():
    missing = [v for v in ("YOUTUBE_API_KEY", "NOTION_TOKEN") if not clean(os.environ.get(v))]
    if missing:
        sys.exit(f"Missing environment variables: {', '.join(missing)}")
    key = clean(os.environ["YOUTUBE_API_KEY"])
    print(f"YouTube API key: {len(key)} characters, starts with '{key[:4]}' (normal keys are 39 chars and start with 'AIza')")
    now = datetime.now(LOCAL_TZ)
    sync_channel(now)
    sync_videos()
    print(f"Done at {now:%Y-%m-%d %H:%M} (SGT)")


if __name__ == "__main__":
    main()
