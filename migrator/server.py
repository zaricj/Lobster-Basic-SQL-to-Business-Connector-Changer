"""Server URL checks and target paths."""

from __future__ import annotations

from urllib.parse import urlparse


def match_server(profiles: list[dict[str, str]], server_url: str) -> bool:
    """Check whether the first 10 profiles belong to the specified server."""

    if not profiles or not server_url.strip():
        return False

    raw = server_url.strip().lower()
    host = urlparse(raw if "://" in raw else f"//{raw}").hostname

    if not host:
        return False

    # Check the first 10 rows of the CSV file's 'ProfileEditURL' column, if the hostname matches the server
    for profile_row in profiles[:10]:
        edit_url = profile_row.get("ProfileEditURL", "").strip()
        edit_host = urlparse(edit_url if "://" in edit_url else f"//{edit_url}").hostname

        if host != edit_host:
            return False

    return True


def determine_sql_property_target_dir(server_url: str) -> str:
    raw = server_url.strip().lower()
    if not raw:
        return ""

    parsed = urlparse(raw if "://" in raw else f"//{raw}")
    host = (parsed.hostname or raw).strip()

    match host:
        case "nesisnct01":
            return r"\\cifs-is\lobster_data$\TEST\conf\SQL"
        case "nesis002":
            return r"\\nesis002\d$\hub\conf\SQL" # \\cifs-is\lobster_data$\PROD\conf\SQL for HA
        case "nesisd02":
            return r"\\nesisd02\d$\Lobster_data\conf\SQL"
        case _:
            return ""
