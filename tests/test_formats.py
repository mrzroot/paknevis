"""Protected regions per syntax: nothing inside them may ever change."""

from __future__ import annotations

import itertools

import pytest

import paknevis
from paknevis.formats import detect_syntax, normalize_syntax, protected_spans
from paknevis.formats.common import gaps, merge_spans

BAD = "كتاب , ?"  # would be changed if it were prose


def _assert_kept(text: str, syntax: str, *fragments: str) -> str:
    fixed = paknevis.fix(text, syntax=syntax)
    for fragment in fragments:
        assert fragment in fixed, f"{fragment!r} was modified in {fixed!r}"
    return fixed


class TestPlain:
    def test_urls_and_emails(self) -> None:
        text = "سایت https://example.com/كتاب?a=1,2 و ایمیل ali.reza@example.co.ir را ببین , لطفا"
        fixed = _assert_kept(text, "plain", "https://example.com/كتاب?a=1,2", "ali.reza@example.co.ir")
        assert fixed.endswith("ببین، لطفاً")

    def test_url_trailing_punctuation_is_prose(self) -> None:
        fixed = paknevis.fix("ببینید (https://example.com/a_(b)) .")
        assert "https://example.com/a_(b)" in fixed

    def test_www_url(self) -> None:
        _assert_kept("به www.example.com/كتاب بروید", "plain", "www.example.com/كتاب")

    def test_inline_backticks(self) -> None:
        _assert_kept(f"دستور `{BAD}` را بزن", "plain", f"`{BAD}`")


class TestRst:
    @pytest.mark.parametrize(
        "token", ["``كتاب , ?``", "``كتاب\nعلي``", "``كتاب\n- علي``", ":ref:`كتاب`", ":py:func:`كتاب`", "`كتاب`:code:"]
    )
    def test_inline(self, token: str) -> None:
        assert paknevis.fix(f"علي {token} علي", syntax="rst") == f"علی {token} علی"

    def test_inline_literal_needs_a_closing_boundary(self) -> None:
        text = "كيهان ``a``b كيهان`` كيهان"
        assert paknevis.fix(text, syntax="rst") == "کیهان ``a``b كيهان`` کیهان"
        assert [d.column for d in paknevis.lint(text, syntax="rst")] == [1, 2, 22, 23]

    def test_delimiters_in_parentheses_do_not_open_a_literal(self) -> None:
        text = "(``) علي ``علي``"
        assert paknevis.fix(text, syntax="rst") == "(``) علی ``علي``"

    @pytest.mark.parametrize("token", ["``علي``b", "a``علي``", r"\``علي``", "``علي"])
    def test_unmatched_delimiters_leave_prose_visible(self, token: str) -> None:
        text = f"{token} علي\r\n\r\nعلي"
        assert paknevis.fix(text, syntax="rst") == text.replace("علي", "علی")

    @pytest.mark.parametrize("token", ["``علي\\``,", "``a``b\r\nعلي``.", r":py:func:`a\`b علي`،", "`علي`:code:!"])
    def test_inline_before_punctuation(self, token: str) -> None:
        assert paknevis.fix(f"علي {token} علي", syntax="rst") == f"علی {token} علی"

    @pytest.mark.parametrize(
        "token",
        ["``علي\n__ علي``", ":code:`علي\r\n__ علي`", "``علي\n.. code:: text\nعلي``", "``علي\n.. _علي: علي``"],
    )
    def test_wrapped_inline_markup_can_contain_block_markers(self, token: str) -> None:
        assert paknevis.fix(f"علي {token} علي", syntax="rst") == f"علی {token} علی"

    def test_literal_block_ends_at_dedent(self) -> None:
        block = f"\n\n    {BAD}  \n\n    {BAD}\n\n"
        assert paknevis.fix(f"  علي ::{block}  علي", syntax="rst") == f"  علی ::{block}  علی"

    def test_quoted_literal(self) -> None:
        block = f"::\n\n> {BAD}\n> {BAD}\n\n"
        assert paknevis.fix(block + "علي", syntax="rst") == block + "علی"

    @pytest.mark.parametrize("intro", ["- مثال::", "- .. code-block:: python"])
    def test_block_in_list_item(self, intro: str) -> None:
        block = f"{intro}\n\n      {BAD}\n\n"
        assert paknevis.fix(block + "  علي", syntax="rst") == block + "  علی"

    @pytest.mark.parametrize("marker", ["1. ", "(1) ", "a. ", "iv) ", "(IX) ", "- - ", "#. A. "])
    @pytest.mark.parametrize("intro", [".. code-block:: python", "مثال::"])
    def test_list_continuation_is_prose(self, marker: str, intro: str) -> None:
        indent = " " * len(marker)
        block = f'{marker}{intro}\n\n{indent}   print("كيهان")\n\n'
        assert paknevis.fix(block + indent + "كيهان", syntax="rst") == block + indent + "کیهان"

    def test_enumerator_and_inline_literal_leave_the_item_text_visible(self) -> None:
        text = "1. كيهان ``كيهان``\n2. كيهان"
        assert paknevis.fix(text, syntax="rst") == "1. کیهان ``كيهان``\n2. کیهان"

    def test_year_in_a_paragraph_and_consecutive_list_items(self) -> None:
        text = "سال\n2026. كيهان\n\n1. علي\n   سال\n   2026. علي\n2. .. code:: text\n\n      علي\n\n3. علي"
        expected = "سال\n۲۰۲۶. کیهان\n\n1. علی\n   سال\n   ۲۰۲۶. علی\n2. .. code:: text\n\n      علي\n\n3. علی"
        assert paknevis.fix(text, syntax="rst") == expected

    @pytest.mark.parametrize("heading", ["علي\n====\n", "......\n علي\n......\n", "علي\r\n----\r\n"])
    def test_directive_immediately_after_a_title(self, heading: str) -> None:
        newline = "\r\n" if "\r" in heading else "\n"
        block = '.. code:: python\n\n   print("علي")\n\n'.replace("\n", newline)
        text = heading + block + "علي"
        assert paknevis.fix(text, syntax="rst") == heading.replace("علي", "علی") + block + "علی"
        assert [d.offset for d in paknevis.lint(text, syntax="rst")] == [text.index("ي"), len(text) - 1]

    @pytest.mark.parametrize(
        ("heading", "expected"),
        [
            ("سلام،دنیا\n=========\n", "سلام، دنیا\n==========\n"),
            ("---------\r\nسلام،دنیا\r\n---------\r\n", "----------\r\nسلام، دنیا\r\n----------\r\n"),
            ("سلام،دنیا\n~~~~~~~~~~~\n", "سلام، دنیا\n~~~~~~~~~~~\n"),
        ],
    )
    def test_title_growth_keeps_the_following_directive_intact(self, heading: str, expected: str) -> None:
        block = '.. code:: python\n\n   print("علي")\n'
        text = heading + block
        (issue,) = paknevis.lint(text, syntax="rst")
        assert (issue.code, issue.offset) == ("PN305", text.index("،"))
        assert paknevis.fix(text, syntax="rst", disable=["PN305"]) == text
        fixed = paknevis.fix(text, syntax="rst")
        assert fixed == expected + block
        assert paknevis.fix(fixed, syntax="rst") == fixed

    @pytest.mark.parametrize(
        "prefix",
        ["علي_\n\nعلي\n====", "كيهان و علي\n============\n\n`كيهان و علي`_", "`abc علي`_\n\nABC  علي\n========"],
    )
    def test_title_used_as_an_implicit_target(self, prefix: str) -> None:
        text = prefix + "\n\nعلي"
        assert paknevis.fix(text, syntax="rst") == prefix + "\n\nعلی"
        assert [d.offset for d in paknevis.lint(text, syntax="rst")] == [len(text) - 1]

    @pytest.mark.parametrize(
        ("title", "reference", "corrected"),
        [
            ("*علي*", "علي_", "*علی*"),
            ("علي و **كيهان**", "`علي و كيهان`_", "علی و **کیهان**"),
            ("كار با ``pip``", "`كار با pip`_", "کار با ``pip``"),
            ("كار با :literal:`pip`", "`كار با pip`_", "کار با :literal:`pip`"),
        ],
    )
    def test_implicit_target_uses_visible_title_text(self, title: str, reference: str, corrected: str) -> None:
        rule = "=" * len(title)
        prefix = f"{reference}\n\n{title}\n{rule}\n\n"
        assert paknevis.fix(prefix + "علي", syntax="rst") == prefix + "علی"
        assert paknevis.fix(f"{title}\n{rule}", syntax="rst") == f"{corrected}\n{rule}"

    def test_unrelated_or_verbatim_references_leave_the_title_editable(self) -> None:
        refs = "\n\nعلي__ `علي`__ كتاب_ ``علي_``\n\n.. code:: text\n\n   علي_"
        assert paknevis.fix("علي\n====" + refs, syntax="rst") == "علی\n====" + refs

    def test_target_and_compact_list_after_titles(self) -> None:
        links = "Guide\n*****\n.. _علي: docs/علي.html\n\nعلي_\n\n"
        items = "More\n~~~~\n1. علي\n2. .. code:: text\n\n      علي\n\n3. علي"
        expected = "More\n~~~~\n1. علی\n2. .. code:: text\n\n      علي\n\n3. علی"
        assert paknevis.fix(links + items, syntax="rst") == links + expected

    @pytest.mark.parametrize("marker", ["1.", "A.", "I."])
    def test_numbered_heading_before_code_is_not_a_list(self, marker: str) -> None:
        prefix = f'{marker} Title\n==========\n.. code:: python\n\n   print("علي")\n\n'
        assert paknevis.fix(prefix + "علي", syntax="rst") == prefix + "علی"
        assert paknevis.fix(f"{marker} علي", syntax="rst") == f"{marker} علی"

    @pytest.mark.parametrize(
        "prefix",
        [".. note:: علي_\n\nعلي\n====", "كيهان و علي\n============\n\n.. warning::\n\n   `كيهان و علي`_"],
    )
    def test_admonition_reference_protects_the_title(self, prefix: str) -> None:
        assert paknevis.fix(prefix + "\n\nعلي", syntax="rst") == prefix + "\n\nعلی"

    @pytest.mark.parametrize(
        "example", ["``علي_``", ".. code:: text\n\n      علي_", "Example::\n\n      علي_", ">>> علي_"]
    )
    def test_examples_in_an_admonition_do_not_reference_a_title(self, example: str) -> None:
        block = f".. tip::\n\n   {example}\n\n"
        assert paknevis.fix(block + "علي\n====", syntax="rst") == block + "علی\n===="

    @pytest.mark.parametrize(
        "directive",
        [
            ".. admonition:: See also\n\n   علي_",
            ".. topic:: `علي`_\n\n   علي",
            ".. figure:: image.png\n   :alt: علي\n\n   علي_",
            ".. table:: علي_\n\n   ====  ====\n   one   two\n   ====  ====",
            ".. parsed-literal::\n\n   علي_",
            ".. list-table::\n\n   * - علي_",
            '.. csv-table::\n\n   "علي_",two',
        ],
    )
    def test_directive_text_can_link_to_a_section(self, directive: str) -> None:
        prefix = f"علي\n====\n\n{directive}\n\n"
        text = prefix + "علي"
        assert paknevis.fix(text, syntax="rst") == prefix + "علی"
        assert [d.offset for d in paknevis.lint(text, syntax="rst")] == [len(text) - 1]

    @pytest.mark.parametrize(
        "directive",
        [
            ".. figure:: docs/علي_.png\n   :alt: علي_\n\n   Caption",
            ".. container::\n\n   .. image:: docs/علي_.png",
            ".. admonition:: See also\n\n   .. code:: text\n\n      علي_",
            ".. sidebar:: Example\n\n   Text::\n\n      علي_",
            ".. topic:: Example\n\n   >>> علي_",
            ".. rubric:: ``علي_``",
        ],
    )
    def test_directive_metadata_and_examples_do_not_link_to_a_section(self, directive: str) -> None:
        prefix = directive + "\n\n"
        assert paknevis.fix(prefix + "علي\n====", syntax="rst") == prefix + "علی\n===="

    @pytest.mark.parametrize("token", ["``print('علي')``", ":code:`علي`", "`علي`:code:"])
    def test_grid_cell_edges_delimit_inline_markup(self, token: str) -> None:
        border = "+---+" + "-" * len(token) + "+\r\n"
        grid = border + f"|علي|{token}|\r\n" + border
        text = grid + "\r\nعلي"
        assert paknevis.fix(text, syntax="rst") == grid.replace("|علي|", "|علی|") + "\r\nعلی"
        assert [(d.line, d.column) for d in paknevis.lint(text, syntax="rst")] == [(2, 4), (5, 3)]

    @pytest.mark.parametrize(
        "block",
        [
            "+----+\n|علي_|\n+----+",
            ".. table:: Table\n\n   +----+\n   |علي_|\n   +----+",
            ".. csv-table:: Table\n\n   one,علي_",
            ".. csv-table:: Table\n\n   one,`علي`_,three",
        ],
    )
    def test_table_cell_reference_protects_the_heading(self, block: str) -> None:
        prefix = f"علي\n====\n\n{block}\n\n"
        assert paknevis.fix(prefix + "علي", syntax="rst") == prefix + "علی"
        assert [d.offset for d in paknevis.lint(prefix + "علي", syntax="rst")] == [len(prefix) + 2]

    def test_grid_keeps_column_widths_when_prose_changes_size(self) -> None:
        grid = "+---------+----------+\n|سلام،دنیا|سلام  دنیا|\n+---------+----------+"
        text = "سلام،دنیا\n=========\n" + grid + "\n\nسلام،دنیا"
        expected = "سلام، دنیا\n==========\n" + grid + "\n\nسلام، دنیا"
        assert paknevis.fix(text, syntax="rst") == paknevis.fix(expected, syntax="rst") == expected

    @pytest.mark.parametrize("text", ["one,علي_", "one|علي_|two", "one|``علي``|two", "one,``علي``"])
    def test_punctuation_in_prose_is_not_a_cell_boundary(self, text: str) -> None:
        doc = f"{text}\n\nعلي\n===="
        assert paknevis.fix(doc, syntax="rst") == doc.replace("علي", "علی")

    def test_grid_keeps_safe_corrections_in_the_same_cell(self) -> None:
        grid = "+-------------+\n|سلام،دنیا علي|\n+-------------+"
        expected = grid.replace("علي", "علی")
        assert paknevis.fix(grid, syntax="rst") == expected
        assert [d.code for d in paknevis.lint(grid, syntax="rst")] == ["PN101"]
        assert paknevis.lint(expected, syntax="rst") == []

    def test_numeric_footnotes_leave_prose_editable(self) -> None:
        text = "علي [12]_ و [12]\n\n.. [12] علي"
        assert paknevis.fix(text, syntax="rst") == "علی [12]_ و [۱۲]\n\n.. [12] علی"

    def test_doctest_input_and_output_end_at_a_blank_line(self) -> None:
        block = '>>> if True:\r\n...     print("علي")\r\nعلي\r\n\r\n'
        assert paknevis.fix(block + "علي", syntax="rst") == block + "علی"

    @pytest.mark.parametrize(
        "token",
        ["``علي\n----\n__ علي``", "``علي\n============\n__ علي``", ":code:`علي\nPart\n====\n.. code:: text\nعلي`"],
    )
    def test_punctuation_inside_wrapped_text_is_not_a_title(self, token: str) -> None:
        assert paknevis.fix(f"علي {token} علي", syntax="rst") == f"علی {token} علی"

    def test_consecutive_directives_and_targets(self) -> None:
        block = ".. _علي:\n.. _كتاب:\n.. note:: علي\n.. example\n.. code:: text\n\n   علي\n\n"
        assert paknevis.fix(block + "علي", syntax="rst") == block + "علی"

    @pytest.mark.parametrize("target", [".. _كيهان:", ".. _manual: docs/كيهان.html", ".. __:", "__"])
    def test_link_target_stops_at_a_blank_line(self, target: str) -> None:
        block = f"{target}\r\n   docs/كيهان.html\r\n\r\n"
        assert paknevis.fix(block + "   كيهان", syntax="rst") == block + "   کیهان"

    def test_target_name_and_reference(self) -> None:
        text = ".. _كيهان:\n\n:ref:`كيهان` كيهان\n\n__كيهان"
        assert paknevis.fix(text, syntax="rst") == ".. _كيهان:\n\n:ref:`كيهان` کیهان\n\n__کیهان"

    @pytest.mark.parametrize("name", ["علي", "علي-كتاب", "علي_2.كتاب:علي+3"])
    def test_simple_reference_and_target_keep_the_same_name(self, name: str) -> None:
        prefix = f"{name}_ ({name}_)، {name}__\n\n.. _{name}:\n__ docs/علي.html\n\n"
        text = prefix + "علي"
        assert paknevis.fix(text, syntax="rst") == prefix + "علی"
        (issue,) = paknevis.lint(text, syntax="rst")
        assert (issue.line, issue.column, issue.offset) == (6, 3, len(text) - 1)

    def test_inline_target_and_phrase_reference(self) -> None:
        text = "علي _`علي` علي\n\nعلي `علي`_ علي"
        assert paknevis.fix(text, syntax="rst") == "علی _`علي` علی\n\nعلی `علي`_ علی"

    def test_ordinary_and_escaped_underscores_are_prose(self) -> None:
        text = r"علي_علي _علي علي\_ علي___ علي_2"
        assert paknevis.fix(text, syntax="rst") == r"علی_علی _علی علی\_ علی___ علی_۲"

    def test_directive_and_its_options(self) -> None:
        directive = f"  .. py:function:: كتاب\n     :option: {BAD}\n\n     {BAD}\n\n"
        assert paknevis.fix(directive + "  علي", syntax="rst") == directive + "  علی"

    def test_plain_prose_is_not_a_block(self) -> None:
        text = "علي:: مثال\n\n    علي\n\n:label: علي\n\n``علي\n\nعلي"
        assert paknevis.fix(text, syntax="rst") == text.replace("علي", "علی")

    def test_only_real_control_comments_take_effect(self) -> None:
        block = "::\n\n    .. paknevis-disable\n\n"
        text = block + "علي\n\n.. paknevis-disable-next-line\nعلي\nعلي"
        assert paknevis.fix(text, syntax="rst") == block + "علی\n\n.. paknevis-disable-next-line\nعلي\nعلی"


class TestMarkdown:
    def test_front_matter(self) -> None:
        text = f"---\ntitle: {BAD}\n---\nمتن , اصلی"
        fixed = _assert_kept(text, "markdown", f"title: {BAD}")
        assert fixed.endswith("متن، اصلی")

    def test_toml_front_matter(self) -> None:
        _assert_kept(f'+++\ntitle = "{BAD}"\n+++\nمتن', "markdown", BAD)

    @pytest.mark.parametrize("fence", ["```", "~~~", "````"])
    def test_fenced_code(self, fence: str) -> None:
        _assert_kept(f"متن\n{fence}python\n{BAD}\n{fence}\nمتن", "markdown", BAD)

    def test_unclosed_fence_protects_rest(self) -> None:
        _assert_kept(f"متن\n```\n{BAD}\n{BAD}", "markdown", f"{BAD}\n{BAD}")

    def test_nested_fence_lengths(self) -> None:
        text = f"````md\n```\n{BAD}\n```\n````\nسلام , دنیا"
        fixed = _assert_kept(text, "markdown", BAD)
        assert fixed.endswith("سلام، دنیا")

    def test_inline_code_spans(self) -> None:
        _assert_kept(f"متغیر `{BAD}` و ``a ` {BAD}`` را ببین", "markdown", f"`{BAD}`", f"``a ` {BAD}``")

    def test_indented_code(self) -> None:
        _assert_kept(f"پاراگراف\n\n    {BAD}\n    {BAD}\n\nمتن", "markdown", f"    {BAD}\n    {BAD}")

    def test_indented_list_content_is_prose(self) -> None:
        text = "- مورد اول\n\n    ادامه , مورد"
        assert paknevis.fix(text, syntax="markdown").endswith("ادامه، مورد")

    def test_links_and_images(self) -> None:
        text = '[متن , پیوند](https://x.org/كتاب "عنوان , ها") و ![تصویر](img/كتاب.png)'
        fixed = _assert_kept(text, "markdown", '(https://x.org/كتاب "عنوان , ها")', "(img/كتاب.png)")
        assert fixed.startswith("[متن، پیوند]")

    def test_reference_links(self) -> None:
        text = '[متن][كتاب]\n\n[كتاب]: https://example.com/كتاب  "عنوان , ها"'
        _assert_kept(text, "markdown", "[كتاب]\n", '[كتاب]: https://example.com/كتاب  "عنوان , ها"')

    def test_autolinks_and_html(self) -> None:
        text = f'<https://example.com/كتاب> و <span title="{BAD}">متن</span> <!-- {BAD} -->'
        _assert_kept(text, "markdown", "<https://example.com/كتاب>", f'title="{BAD}"', f"<!-- {BAD} -->")

    def test_math(self) -> None:
        text = f"فرمول $a,b ? c$ و\n$$\n{BAD}\n$$\nو $$x , y$$"
        _assert_kept(text, "markdown", "$a,b ? c$", f"$$\n{BAD}\n$$", "$$x , y$$")

    def test_dollar_amounts_are_not_math(self) -> None:
        assert paknevis.fix("قیمت $5 و $10 است , خوب", syntax="markdown").endswith("خوب")

    def test_ordered_list_markers_keep_ascii_digits(self) -> None:
        fixed = paknevis.fix("1. مورد اول\n2) مورد دوم\n10. مورد 3", syntax="markdown")
        assert fixed == "1. مورد اول\n2) مورد دوم\n10. مورد ۳"

    def test_footnotes_emoji_attributes_and_escapes(self) -> None:
        text = r"متن[^كتاب] :smile_cat: {#كتاب .x} \* \_ و"
        _assert_kept(text, "markdown", "[^كتاب]", ":smile_cat:", "{#كتاب .x}", r"\* \_")

    def test_templates(self) -> None:
        _assert_kept("{{ كتاب , ? }} و {% if كتاب %}", "markdown", "{{ كتاب , ? }}", "{% if كتاب %}")


class TestHtml:
    def test_tags_attributes_and_raw_elements(self) -> None:
        text = (
            f'<p class="x" title="{BAD}">سلام , دنیا</p><pre>{BAD}</pre>'
            f"<code>{BAD}</code><script>var a = '{BAD}';</script><style>/* {BAD} */</style>"
        )
        fixed = _assert_kept(
            text, "html", f'title="{BAD}"', f"<pre>{BAD}</pre>", f"<code>{BAD}</code>", f"'{BAD}'", f"/* {BAD} */"
        )
        assert "سلام، دنیا" in fixed

    def test_entities_and_comments(self) -> None:
        _assert_kept("کتاب&nbsp;ها &#x200c; <!-- كتاب , --> &laquo;", "html", "&nbsp;", "&#x200c;", "<!-- كتاب , -->")

    def test_doctype(self) -> None:
        _assert_kept("<!DOCTYPE html><p>سلام</p>", "html", "<!DOCTYPE html>")


class TestLatex:
    def test_commands_and_arguments(self) -> None:
        text = r"متن \cite{كتاب,ها} و \ref{fig:كتاب} و \label{sec:a} و \includegraphics[width=0.5\textwidth]{img/كتاب}"
        _assert_kept(text, "latex", r"\cite{كتاب,ها}", r"\ref{fig:كتاب}", r"[width=0.5\textwidth]{img/كتاب}")

    def test_text_commands_are_prose(self) -> None:
        fixed = paknevis.fix(r"\section{بيان مسئله} \textbf{نکته , مهم} \caption[كوتاه]{عنوان ها}", syntax="latex")
        assert fixed == "\\section{بیان مسئله} \\textbf{نکته، مهم} \\caption[كوتاه]{عنوان\u200cها}"

    def test_xepersian_latin_text(self) -> None:
        text = "مدل \\lr{Hello, world?} و \\latin{a , b}\n\\begin{latin}\nEnglish , text ?\n\\end{latin}"
        _assert_kept(text, "latex", r"\lr{Hello, world?}", r"\latin{a , b}", "English , text ?")

    def test_math(self) -> None:
        text = r"فرمول $a , b ?$ و $$x,y$$ و \(c , d\) و \[e , f\] و \$ دلار , بله"
        fixed = _assert_kept(text, "latex", "$a , b ?$", "$$x,y$$", r"\(c , d\)", r"\[e , f\]", r"\$")
        assert fixed.endswith("دلار، بله")

    @pytest.mark.parametrize("env", ["equation", "align*", "verbatim", "lstlisting", "minted", "tikzpicture", "LTR"])
    def test_protected_environments(self, env: str) -> None:
        _assert_kept(f"\\begin{{{env}}}\n{BAD}\n\\end{{{env}}}\nسلام , دنیا", "latex", BAD)

    def test_comments(self) -> None:
        fixed = _assert_kept(f"سلام , دنیا % {BAD}\n\\% درصد , بله", "latex", f"% {BAD}")
        assert fixed.startswith("سلام، دنیا")
        assert fixed.endswith("\\% درصد، بله")

    def test_verb(self) -> None:
        _assert_kept(rf"دستور \verb|{BAD}| و \verb+{BAD}+", "latex", f"|{BAD}|", f"+{BAD}+")

    def test_tabular_spec_and_line_breaks(self) -> None:
        text = "\\begin{tabular}{|c|c|}\nروش & دقت \\\\[2pt]\n\\end{tabular}"
        assert paknevis.fix(text, syntax="latex") == text

    def test_href_second_argument_is_prose(self) -> None:
        fixed = paknevis.fix(r"\href{https://x.org/كتاب}{پیوند , سایت}", syntax="latex")
        assert fixed == r"\href{https://x.org/كتاب}{پیوند، سایت}"

    def test_extra_text_commands(self) -> None:
        text = r"\myemph{نکته , مهم}"
        assert paknevis.fix(text, syntax="latex") == text
        assert paknevis.fix(text, syntax="latex", latex_text_commands=["myemph"]) == r"\myemph{نکته، مهم}"


class TestDirectives:
    def test_disable_enable_region(self) -> None:
        text = "<!-- paknevis-disable -->\nسلام , دنیا\n<!-- paknevis-enable -->\nسلام , دنیا"
        assert paknevis.fix(text, syntax="markdown").endswith("\nسلام، دنیا")
        assert "\nسلام , دنیا\n" in paknevis.fix(text, syntax="markdown")

    def test_disable_line_and_next_line(self) -> None:
        text = "سلام , دنیا % paknevis-disable-line\n% paknevis-disable-next-line\nسلام , دنیا\nسلام , دنیا"
        assert paknevis.fix(text, syntax="latex") == text.rsplit("\n", 1)[0] + "\nسلام، دنیا"

    def test_unterminated_disable(self) -> None:
        text = "سلام , دنیا\n<!-- paknevis-disable -->\nسلام , دنیا"
        assert paknevis.fix(text, syntax="html") == "سلام، دنیا\n<!-- paknevis-disable -->\nسلام , دنیا"

    def test_plain_text_directive(self) -> None:
        text = "# paknevis-disable-next-line\nسلام , دنیا"
        assert paknevis.fix(text) == text

    def test_directive_in_code_block_ignored(self) -> None:
        text = "```\n<!-- paknevis-disable -->\n```\nسلام , دنیا"
        assert paknevis.fix(text, syntax="markdown").endswith("سلام، دنیا")

    def test_stray_enable(self) -> None:
        text = "<!-- paknevis-enable -->\nسلام , دنیا"
        assert paknevis.fix(text, syntax="markdown").endswith("سلام، دنیا")


class TestHelpers:
    def test_merge_and_gaps(self) -> None:
        assert merge_spans([(5, 7), (0, 2), (1, 3), (7, 9), (4, 4)]) == [(0, 3), (5, 9)]
        assert gaps(10, [(0, 3), (5, 9)]) == [(3, 5), (9, 10)]
        assert gaps(3, []) == [(0, 3)]

    @pytest.mark.parametrize(
        ("name", "syntax"),
        [
            ("a.md", "markdown"),
            ("A.MARKDOWN", "markdown"),
            ("guide.RST", "rst"),
            ("x.tex", "latex"),
            ("p.htm", "html"),
            ("r.txt", "plain"),
            ("x", "plain"),
        ],
    )
    def test_detect_syntax(self, name: str, syntax: str) -> None:
        assert detect_syntax(name) == syntax

    def test_normalize_syntax(self) -> None:
        assert normalize_syntax("MD") == "markdown"
        assert normalize_syntax(".tex") == "latex"
        assert normalize_syntax(".RST") == "rst"
        with pytest.raises(ValueError, match="unknown syntax"):
            normalize_syntax("unknown")

    def test_protected_spans_are_merged(self) -> None:
        spans = protected_spans("`a` https://x.org `b`", "markdown")
        assert spans == sorted(spans)
        assert all(a[1] < b[0] for a, b in itertools.pairwise(spans))
