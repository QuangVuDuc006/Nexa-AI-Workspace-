import json
import shutil
import subprocess
from pathlib import Path

import pytest


PROJECT_DIR = Path(__file__).resolve().parents[1]


def run_markdown_module(script, tmp_path):
    node = shutil.which("node")

    if not node:
        pytest.skip("node is not available")

    source = PROJECT_DIR / "static" / "js" / "render" / "markdown.js"
    module_path = tmp_path / "markdown.mjs"
    module_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    runner = tmp_path / "runner.mjs"
    runner.write_text(script.replace("__MODULE__", module_path.as_uri()), encoding="utf-8")
    result = subprocess.run(
        [node, str(runner)],
        check=True,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    return json.loads(result.stdout)


def test_math_token_detection_ignores_escaped_word_fragments(tmp_path):
    result = run_markdown_module(
        """
        import { findMathToken } from "__MODULE__";
        console.log(JSON.stringify({
          bad: findMathToken("Point process\\\\( ing = \\\\) xu ly"),
          equation: findMathToken("Cong thuc \\\\( x = 1 \\\\)"),
          command: findMathToken("Can bac hai \\\\( \\\\sqrt{x} \\\\)")
        }));
        """,
        tmp_path,
    )

    assert result["bad"] is None
    assert result["equation"]["raw"] == "x = 1"
    assert result["command"]["raw"] == "\\sqrt{x}"


def test_standalone_math_detection_rejects_markdown_prose_and_incomplete_word_fragments(tmp_path):
    result = run_markdown_module(
        """
        import { looksLikeStandaloneMathLine } from "__MODULE__";
        console.log(JSON.stringify({
          markdownProse: looksLikeStandaloneMathLine("> **Scale of change = scale of plan**"),
          prose: looksLikeStandaloneMathLine("Scale of change = scale of plan"),
          fragment: looksLikeStandaloneMathLine("nge ="),
          htmlSuffix: looksLikeStandaloneMathLine("TML →"),
          fileSuffix: looksLikeStandaloneMathLine("ile →"),
          vietnameseSuffix: looksLikeStandaloneMathLine("ng →"),
          nested: looksLikeStandaloneMathLine("\\\\( nge = \\\\)"),
          equation: looksLikeStandaloneMathLine("x = y"),
          exponent: looksLikeStandaloneMathLine("E = mc^2"),
          arrow: looksLikeStandaloneMathLine("x → y"),
          root: looksLikeStandaloneMathLine("√x"),
          fraction: looksLikeStandaloneMathLine("\\\\frac{a}{b}")
        }));
        """,
        tmp_path,
    )

    assert result == {
        "markdownProse": False,
        "prose": False,
        "fragment": False,
        "htmlSuffix": False,
        "fileSuffix": False,
        "vietnameseSuffix": False,
        "nested": False,
        "equation": True,
        "exponent": True,
        "arrow": True,
        "root": True,
        "fraction": True,
    }


def test_malformed_nested_prose_math_delimiters_are_unwrapped_without_changing_real_math(tmp_path):
    result = run_markdown_module(
        """
        import { normalizeEscapedLatex } from "__MODULE__";
        const broken = "\\\\[ > **Scale of cha\\\\( nge = \\\\) scale of plan** \\\\]";
        const prose = "Tiny update: chỉ 1 file HTML → rollback nếu fail";
        console.log(JSON.stringify({
          repaired: normalizeEscapedLatex(broken),
          prose: normalizeEscapedLatex(prose),
          inlineMath: normalizeEscapedLatex("Value: \\\\( x = y \\\\)"),
          displayMath: normalizeEscapedLatex("\\\\[ E = mc^2 \\\\]")
        }));
        """,
        tmp_path,
    )

    assert result["repaired"] == "> **Scale of change = scale of plan**"
    assert result["prose"] == "Tiny update: chỉ 1 file HTML → rollback nếu fail"
    assert result["inlineMath"] == "Value: \\( x = y \\)"
    assert result["displayMath"] == "\\[ E = mc^2 \\]"


def test_chat_math_pipeline_does_not_scan_plain_text_for_inline_math_fragments():
    chat_js = (PROJECT_DIR / "static" / "chat.js").read_text(encoding="utf-8")

    assert "normalizePlainMath" not in chat_js
    assert "normalizeStandaloneMathLines(protectedBareMath.text)" in chat_js
    assert "looksLikeStandaloneMathLine" in chat_js
