import unittest

from answer_steps import extract_steps


class ExtractStepsTests(unittest.TestCase):
    def test_markers_and_indent(self):
        text = ("- [ ] dash\n * [ ] star\n  + [ ] plus\n   - [ ] three\n"
                "    - [ ] four\n\t- [ ] tab\n1. [ ] dot\n22) [ ] paren\n")
        self.assertEqual(extract_steps(text),
                         ["dash", "star", "plus", "three", "dot", "paren"])

    def test_checked_non_tasks_and_empty(self):
        text = ("- [x] done\n- [X] done\n- [ ]   \n- [ ]\n- item\n"
                "* [ ]not a task\n1. [ ]no space\n- [ ]foo\n- [  ] wide\n")
        self.assertEqual(extract_steps(text), [])

    def test_body_preserved_and_dedup_order(self):
        text = ("- [ ]  **粗体** <b>中文</b> &amp; `x`  \n- [ ] 重复\n"
                "- [ ] 重复\n- [ ] 重复 \n- [ ] A\n- [ ] a\n1) [ ] 第二项\n")
        self.assertEqual(
            extract_steps(text),
            ["**粗体** <b>中文</b> &amp; `x`", "重复", "A", "a", "第二项"],
        )

    def test_code_fences(self):
        text = ("```python\n- [ ] no1\n~~~\n- [ ] no2\n```\n- [ ] yes1\n"
                "~~~~ js\n- [ ] no3\n~~~\n- [ ] no4\n~~~~~\n"
                "   ```\n- [ ] no5\n   ````\n- [ ] yes2\n"
                "```\n- [ ] no6\n````\n- [ ] yes3\n")
        self.assertEqual(extract_steps(text), ["yes1", "yes2", "yes3"])
        self.assertEqual(extract_steps("~~~\n- [ ] no\n"), [])
        self.assertEqual(extract_steps("- [ ] before\n~~~\n- [ ] after\n"),
                         ["before"])

    def test_limits(self):
        sixty = "a" * 600
        self.assertEqual(
            extract_steps(f"- [ ] {sixty}\n- [ ] {'b' * 601}\n"), [sixty])
        result = extract_steps("\n".join(f"- [ ] item {i}" for i in range(100)))
        self.assertEqual(len(result), 80)
        self.assertEqual(result[-1], "item 79")

    def test_crlf_and_blank(self):
        self.assertEqual(extract_steps("\r\n- [ ] 中文\r\n\r\n"), ["中文"])


if __name__ == "__main__":
    unittest.main()
