"""Compare channel-level metrics across configured YouTube accounts."""

from datetime import date, timedelta

from youtube_mcp.auth import current_channel, in_mcp_call
from youtube_mcp.server import auth, mcp

_BASE_METRICS = (
    "views,estimatedMinutesWatched,averageViewDuration,"
    "subscribersGained,subscribersLost"
)


def _date_range(start_date: str | None, end_date: str | None) -> tuple[str, str]:
    end = end_date or date.today().isoformat()
    start = start_date or (date.fromisoformat(end) - timedelta(days=28)).isoformat()
    return start, end


def _compare_channel(
    channel: dict,
    start_date: str,
    end_date: str,
    include_revenue: bool,
) -> dict:
    channel_id = channel.get("channel_id")
    result = {
        "channel_id": channel_id,
        "title": channel.get("title"),
        "handle": channel.get("handle"),
    }
    token = current_channel.set(channel_id)
    mcp_call_token = in_mcp_call.set(True)
    try:
        youtube = auth.build_youtube_service()
        response = (
            youtube.channels()
            .list(part="snippet,statistics", mine=True)
            .execute()
        )
        items = response.get("items", [])
        if not items:
            raise ValueError("No channel data was returned by the YouTube Data API.")
        item = items[0]
        snippet = item.get("snippet", {})
        statistics = item.get("statistics", {})
        result.update(
            {
                "channel_id": item.get("id", channel_id),
                "title": snippet.get("title", channel.get("title")),
                "subscribers": int(statistics.get("subscriberCount", 0)),
                "total_views": int(statistics.get("viewCount", 0)),
                "video_count": int(statistics.get("videoCount", 0)),
            }
        )

        metrics = _BASE_METRICS
        if include_revenue:
            metrics = f"{metrics},estimatedRevenue"
        analytics = auth.build_youtube_analytics_service()
        report = (
            analytics.reports()
            .query(
                ids="channel==MINE",
                startDate=start_date,
                endDate=end_date,
                metrics=metrics,
            )
            .execute()
        )
        headers = [header["name"] for header in report.get("columnHeaders", [])]
        rows = report.get("rows", [])
        result["analytics"] = dict(zip(headers, rows[0])) if rows else {}
    except Exception as error:
        result["error"] = str(error)
    finally:
        in_mcp_call.reset(mcp_call_token)
        current_channel.reset(token)
    return result


@mcp.tool()
def youtube_compare_channels(
    channels: list[str],
    start_date: str | None = None,
    end_date: str | None = None,
    include_revenue: bool = False,
) -> dict:
    """Compare Data API and Analytics metrics for two or more configured channels.

    Args:
        channels: Channel IDs, titles, or handles to compare.
        start_date: Analytics start date (YYYY-MM-DD), defaulting to 28 days ago.
        end_date: Analytics end date (YYYY-MM-DD), defaulting to today.
        include_revenue: Include estimated revenue in the Analytics API query.
    """
    if len(channels) < 2:
        return {"error": "At least two channels are required for comparison."}

    try:
        start_date, end_date = _date_range(start_date, end_date)
    except ValueError as error:
        return {"error": f"Invalid date range: {error}"}

    results = []
    for selector in channels:
        try:
            channel = auth.channel_store.resolve(selector)
        except Exception as error:
            results.append({"channel": selector, "error": str(error)})
            continue
        results.append(
            _compare_channel(channel, start_date, end_date, include_revenue)
        )

    return {
        "start_date": start_date,
        "end_date": end_date,
        "channels": results,
    }
