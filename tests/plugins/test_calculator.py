"""Calculator plugin tests: safe evaluation, precedence, guarded failures."""

from __future__ import annotations

import pytest

from assistant.plugins.builtin.calculator import CalculatorPlugin


@pytest.fixture
def calculator() -> CalculatorPlugin:
    return CalculatorPlugin()


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3", "= 5"),
        ("2 + 3 * 4", "= 14"),  # precedence
        ("(2 + 3) * 4", "= 20"),
        ("7 / 2", "= 3.5"),
        ("7 // 2", "= 3"),
        ("7 % 3", "= 1"),
        ("2 ** 10", "= 1024"),
        ("-5 + 2", "= -3"),
        ("sqrt(16)", "= 4"),
        ("round(2.678, 2)", "= 2.68"),
        ("min(3, 1, 2)", "= 1"),
        ("max(3, 1, 2)", "= 3"),
        ("floor(2.9) + ceil(2.1)", "= 5"),
    ],
)
async def test_evaluates_expressions(
    calculator: CalculatorPlugin, expression: str, expected: str
) -> None:
    result = await calculator.execute({"expression": expression})
    assert result.endswith(expected), result


async def test_constants_are_available(calculator: CalculatorPlugin) -> None:
    result = await calculator.execute({"expression": "pi"})
    assert result.startswith("pi = 3.14159")


@pytest.mark.parametrize(
    ("expression", "fragment"),
    [
        ("1 / 0", "division by zero"),
        ("2 +", "not a valid expression"),
        ("__import__('os').system('dir')", "only these functions"),
        ("os.path", "unsupported syntax"),
        ("unknown_var + 1", "unknown name"),
        ("[1, 2, 3]", "unsupported syntax"),
        ("'a' + 'b'", "unsupported literal"),
        ("2 ** 99999", "exponent too large"),
        ("sqrt(-1)", "sqrt"),
    ],
)
async def test_invalid_or_dangerous_input_is_an_error_string(
    calculator: CalculatorPlugin, expression: str, fragment: str
) -> None:
    result = await calculator.execute({"expression": expression})
    assert result.startswith("ERROR:")
    assert fragment in result


async def test_missing_expression_is_an_error(calculator: CalculatorPlugin) -> None:
    assert (await calculator.execute({})).startswith("ERROR:")
    assert (await calculator.execute({"expression": "  "})).startswith("ERROR:")
