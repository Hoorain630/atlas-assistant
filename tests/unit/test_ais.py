"""Tests for the Atlas Instruction Set and permission model extensions."""

import pytest

from atlas.core.errors import ExecutionError
from atlas.execution.actions import AIS_VERSION, Action
from atlas.execution.ais import Instruction, parse_instruction
from atlas.execution.permissions import PermissionClass, strictest


class TestAIS:
    def test_instruction_is_the_action_model(self) -> None:
        assert Instruction is Action

    def test_parse_valid_instruction(self) -> None:
        instruction = parse_instruction(
            {"type": "application.launch", "parameters": {"name": "notepad"}}
        )
        assert instruction.ais_version == AIS_VERSION
        assert instruction.type == "application.launch"

    def test_parse_rejects_malformed_payloads(self) -> None:
        with pytest.raises(ExecutionError, match="Invalid AIS instruction"):
            parse_instruction({"type": "Not Valid!"})
        with pytest.raises(ExecutionError, match="Invalid AIS instruction"):
            parse_instruction({"type": "read_file", "python_code": "import os"})

    def test_parse_rejects_future_versions(self) -> None:
        with pytest.raises(ExecutionError, match="AIS v99"):
            parse_instruction({"type": "read_file", "ais_version": 99})

    def test_older_versions_accepted(self) -> None:
        assert parse_instruction({"type": "read_file", "ais_version": 1}).ais_version == 1


class TestPermissionLevels:
    def test_runtime_aliases_map_to_charter_classes(self) -> None:
        assert PermissionClass.CONFIRMATION_REQUIRED is PermissionClass.MODERATE
        assert PermissionClass.HIGH_RISK is PermissionClass.DANGEROUS

    def test_critical_is_declaration_only(self) -> None:
        # Escalation ladder caps at DANGEROUS; CRITICAL is never created by policy.
        assert PermissionClass.DANGEROUS.escalated() is PermissionClass.DANGEROUS
        assert PermissionClass.CRITICAL.escalated() is PermissionClass.CRITICAL
        assert PermissionClass.CRITICAL.rank > PermissionClass.DANGEROUS.rank

    def test_confirmation_requirements(self) -> None:
        assert not PermissionClass.SAFE.requires_confirmation
        assert PermissionClass.CONFIRMATION_REQUIRED.requires_confirmation
        assert PermissionClass.HIGH_RISK.requires_confirmation
        assert PermissionClass.CRITICAL.requires_confirmation

    def test_strictest_merge(self) -> None:
        assert strictest(PermissionClass.SAFE, PermissionClass.CRITICAL) is (
            PermissionClass.CRITICAL
        )
        assert strictest(PermissionClass.DANGEROUS, PermissionClass.MODERATE) is (
            PermissionClass.DANGEROUS
        )
