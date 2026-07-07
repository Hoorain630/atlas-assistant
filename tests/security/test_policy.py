"""Permission policy tests: allow/block globs, block-wins, fail-closed."""

from __future__ import annotations

import pytest

from assistant.security.policy import PermissionPolicy


def test_default_policy_allows_everything() -> None:
    policy = PermissionPolicy()
    assert policy.check(("database", "network")).allowed
    assert policy.check(()).allowed  # a permissionless plugin is always fine


def test_allow_list_restricts_to_matching_permissions() -> None:
    policy = PermissionPolicy(allow=("database", "clock*"))

    assert policy.check(("database",)).allowed
    assert policy.check(("clock.read",)).allowed  # glob
    decision = policy.check(("network",))
    assert not decision.allowed
    assert "not covered by the allow-list" in decision.reason


def test_block_list_wins_over_allow() -> None:
    policy = PermissionPolicy(allow=("*",), block=("network", "system*"))

    assert policy.check(("database",)).allowed
    blocked = policy.check(("network",))
    assert not blocked.allowed
    assert "blocked by pattern" in blocked.reason
    assert not policy.check(("system.shell",)).allowed  # glob block


def test_block_wins_even_when_also_allowed() -> None:
    # Same tag in both lists -> block must win (fail-closed).
    policy = PermissionPolicy(allow=("network",), block=("network",))
    assert not policy.check(("network",)).allowed


def test_all_declared_permissions_must_pass() -> None:
    policy = PermissionPolicy(allow=("database",))
    # One allowed, one not -> the whole action is refused.
    assert not policy.check(("database", "network")).allowed


@pytest.mark.parametrize(
    ("allow", "permission", "expected"),
    [
        (("file.*",), "file.read", True),
        (("file.*",), "file.write", True),
        (("file.read",), "file.write", False),
        (("*",), "anything.at.all", True),
    ],
)
def test_glob_matching(allow: tuple[str, ...], permission: str, expected: bool) -> None:
    assert PermissionPolicy(allow=allow).check((permission,)).allowed is expected
