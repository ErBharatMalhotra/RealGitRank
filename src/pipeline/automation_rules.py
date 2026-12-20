"""The single public automation-login rule used by ingest and ranking.

Keeping the regex and predicate together prevents the ingest filter and the
DuckDB scoring filter from excluding different accounts. This module is kept
dependency-free so every pipeline stage can import it.
"""
import re

# GitHub app actors commonly use names such as ``dependabot[bot]``. Brackets
# are not valid in ordinary GitHub usernames, so an unanchored ``[bot]`` match
# is intentional and agrees with the ingest rule that has always been used.
EXCLUDED_LOGIN_REGEX = (
    r"(\[bot\]|-bot$|^bot-|-ci$|^dependabot|^renovate|^github-actions"
    r"|^mergify|^snyk-bot|^greenkeeper|-automation$|-mirror$|^copilot$)"
)
_EXCLUDED_LOGIN = re.compile(EXCLUDED_LOGIN_REGEX, re.IGNORECASE)


def is_bot_login(login):
    """Return True for a missing login or one matched by the public rule."""
    return not login or _EXCLUDED_LOGIN.search(str(login)) is not None
