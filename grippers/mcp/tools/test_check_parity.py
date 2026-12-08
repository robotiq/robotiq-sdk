#!/usr/bin/env python3
"""Tests for check_parity.py: run with `python3 test_check_parity.py`."""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_parity as cp  # noqa: E402

TOOLS = pathlib.Path(__file__).resolve().parent
PROJECT = TOOLS.parent
INCLUDE = PROJECT.parent / "sdk_cpp" / "include" / "Robotiq"

HEADER = textwrap.dedent(
    """\
    #pragma once
    namespace Robotiq {
    //! doc mentioning ghost(), not a function
    class Widget
    {
    public:
       explicit Widget(int a = std::chrono::seconds(3).count());
       ~Widget();
       Widget(const Widget&) = delete;
       [[nodiscard]] int spinSpeed() const;
       void inlineBody() { helperCall(); }
    private:
       void hidden();
    };
    namespace detail { void internal(); }
    ActivationResult doThing(Widget& w, int t = 5);
    inline constexpr int kLimit = 3;
    [[nodiscard]] constexpr double convert(double x) { return x * scale(x); }
    enum class Level : unsigned char { None = 0, Low = 1, High = 2 };
    }
    """
)


def public_names(text):
    return cp.public_functions(text)


class PublicFunctions(unittest.TestCase):
    def test_finds_free_functions_methods_and_constructors(self):
        names = public_names(HEADER)
        self.assertEqual(
            {"Widget::Widget", "Widget::spinSpeed", "Widget::inlineBody", "doThing", "convert"}, names
        )

    def test_a_member_is_named_after_its_innermost_class(self):
        header = "class Outer { public: class Inner { public: void deep(); }; void top(); };\n"
        self.assertEqual({"Inner::deep", "Outer::top"}, public_names(header))

    def test_a_struct_member_is_public_by_default(self):
        self.assertEqual({"Plain::size"}, public_names("struct Plain { int size() const; };\n"))

    def test_a_struct_named_in_a_base_class_does_not_make_the_class_public(self):
        self.assertEqual(set(), public_names("class Foo : public Base<struct Tag> { void f(); };\n"))

    def test_a_private_nested_class_keeps_its_members_private(self):
        header = "class Outer { class Inner { public: void deep(); }; public: void top(); };\n"
        self.assertEqual({"Outer::top"}, public_names(header))

    def test_an_attribute_before_a_class_name_is_skipped(self):
        self.assertEqual({"Foo::f"}, public_names("class [[nodiscard]] Foo { public: void f(); };\n"))

    def test_two_classes_with_a_member_of_the_same_name_are_two_functions(self):
        header = "struct A { int raw() const; };\nstruct B { int raw() const; };\n"
        self.assertEqual({"A::raw", "B::raw"}, public_names(header))

    def test_reads_a_class_template_whose_header_holds_nested_angle_brackets(self):
        header = (
            "namespace Robotiq {\n"
            "template <typename T, typename = std::enable_if_t<std::is_integral<T>::value>>\n"
            "class Box { public: void put(T value); };\n"
            "}\n"
        )
        self.assertEqual({"Box::put"}, public_names(header))

    def test_reads_the_functions_of_an_extern_c_block(self):
        self.assertEqual({"c_function"}, public_names('extern "C" { void c_function(int); }'))

    def test_ignores_the_functions_of_an_anonymous_namespace(self):
        self.assertEqual({"shown"}, public_names("namespace { void hidden(); }\nvoid shown();\n"))

    def test_a_line_comment_holding_a_block_comment_opener_hides_nothing(self):
        header = "void before();\n// see the /* marker\nvoid hidden();\n/* later */\nvoid after();\n"
        self.assertEqual({"before", "hidden", "after"}, public_names(header))

    def test_a_string_holding_two_slashes_hides_nothing(self):
        header = 'inline const char* url() { return "https://x"; }\nvoid after();\n'
        self.assertEqual({"url", "after"}, public_names(header))

    def test_a_quote_character_literal_hides_nothing(self):
        self.assertEqual({"quote", "after"}, public_names("char quote() { return '\"'; }\nvoid after();\n"))

    def test_a_macro_continued_over_several_lines_declares_nothing(self):
        header = "#define DECLARE(x) \\\n   void leaked(x); \\\n   void alsoLeaked(x)\nvoid after();\n"
        self.assertEqual({"after"}, public_names(header))


class Unbalanced(unittest.TestCase):
    CONDITIONAL = "#if A\nclass W {\n#else\nclass W : public B {\n#endif\npublic: void alpha(); };\nvoid after();\n"

    def test_a_header_whose_braces_do_not_balance_is_refused(self):
        with self.assertRaises(ValueError):
            cp.public_functions(self.CONDITIONAL)

    def test_a_header_whose_parentheses_do_not_balance_is_refused(self):
        with self.assertRaises(ValueError):
            cp.public_functions("void f(int a,\n#if A\n long b\n#endif\n int c; void after();\n")


class Enumerators(unittest.TestCase):
    def test_reads_the_enumerators_and_renames_python_keywords(self):
        self.assertEqual({"Level": {"None_", "Low", "High"}}, cp.enumerators(HEADER))

    def test_reads_bound_enum_members(self):
        binding = 'nb::enum_<Level>(m, "Level").value("None_", Level::None).value("Low", Level::Low);'
        self.assertEqual({"Level": {"None_", "Low"}}, cp.bound_enumerators(binding))

    def test_the_real_headers_and_bindings_share_enums_to_compare(self):
        header_text = " ".join(path.read_text(encoding="utf-8") for path in cp.public_headers(INCLUDE))
        binding_text = " ".join(path.read_text(encoding="utf-8") for path in (PROJECT / "bindings" / "src").glob("*.cpp"))
        shared = set(cp.enumerators(header_text)) & set(cp.bound_enumerators(binding_text))
        self.assertGreaterEqual(shared, {"GripperFault", "ControllerFault", "FaultSeverity", "MotionOutcome"})


class RealHeaders(unittest.TestCase):
    def test_finds_the_functions_the_bindings_exist_for(self):
        found = set()
        for header in cp.public_headers(INCLUDE):
            found |= public_names(header.read_text(encoding="utf-8"))
        canaries = {
            "Gripper::Gripper",
            "FaultStatus::raw",
            "GripperStatusFlags::objectDetection",
            "activate",
            "recoverFromFault",
            "makeFakeGripper",
            "profileNamed",
            "severity",
            "moveTo",
            "open",
            "close",
            "getState",
            "getHealth",
            "describeFaults",
        }
        self.assertLessEqual(canaries, found)


class PublicHeaders(unittest.TestCase):
    def test_every_header_outside_detail_is_public_and_two_detail_headers_are_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            include = pathlib.Path(tmp)
            for name in (
                "gripper.hpp",
                "extra.hpp",
                "gripper/a.hpp",
                "gripper/fake/b.hpp",
                "detail/hidden.hpp",
                "detail/control.hpp",
                "detail/motion_outcome.hpp",
            ):
                (include / name).parent.mkdir(parents=True, exist_ok=True)
                (include / name).write_text("")
            found = {path.relative_to(include).as_posix() for path in cp.public_headers(include)}
        self.assertEqual(
            {
                "gripper.hpp",
                "extra.hpp",
                "gripper/a.hpp",
                "gripper/fake/b.hpp",
                "detail/control.hpp",
                "detail/motion_outcome.hpp",
            },
            found,
        )


class Naming(unittest.TestCase):
    def test_snake_case(self):
        self.assertEqual("spin_speed", cp.snake("spinSpeed"))
        self.assertEqual("move_to", cp.snake("moveTo"))
        self.assertEqual("open", cp.snake("open"))
        self.assertEqual("Widget", cp.snake("Widget"))
        self.assertEqual("make_fake_gripper", cp.snake("makeFakeGripper"))


class Check(unittest.TestCase):
    WIDGET = 'nb::class_<Widget>(m, "Widget").def(nb::init<int>()).def("spin_speed", f).def("inline_body", g);'
    FREE = ' m.def("do_thing", f); m.def("convert", f);'
    LEVEL = (
        ' nb::enum_<Level>(m, "Level").value("None_", Level::None).value("Low", Level::Low)'
        '.value("High", Level::High);'
    )
    FULL = WIDGET + FREE + LEVEL
    OTHER = "namespace Robotiq { enum class Other { Zed }; }\n"

    def run_check(self, binding, not_exposed, header=HEADER):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "include").mkdir()
            (root / "include" / "w.hpp").write_text(header)
            (root / "src").mkdir()
            (root / "src" / "w.cpp").write_text(binding)
            (root / "not_exposed.txt").write_text(not_exposed)
            return cp.check([root / "include" / "w.hpp"], root / "src", root / "not_exposed.txt")

    def without(self, text):
        return self.FULL.replace(text, "")

    def test_passes_when_everything_is_bound(self):
        self.assertEqual([], self.run_check(self.FULL, ""))

    def test_binds_through_def_prop_and_def_static_forms(self):
        binding = self.FULL.replace(
            '.def("spin_speed", f).def("inline_body", g)', '.def_prop_ro("spin_speed", f).def_static("inline_body", g)'
        )
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_semicolon_inside_a_docstring_does_not_end_the_chain(self):
        binding = self.FULL.replace('.def("spin_speed", f)', '.def("spin_speed", f, "docs; with a semicolon")')
        self.assertEqual([], self.run_check(binding, ""))

    def test_an_argument_name_does_not_count_as_a_binding(self):
        binding = self.FULL.replace('.def("spin_speed", f)', '.def("other", nb::arg("spin_speed"))')
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::spinSpeed", problems[0])

    def test_a_commented_out_binding_does_not_count(self):
        binding = self.FULL.replace('.def("spin_speed", f)', '\n// .def("spin_speed", f)\n/* .def("spin_speed", f) */')
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::spinSpeed", problems[0])

    def test_fails_on_an_unbound_function(self):
        problems = self.run_check(self.without('.def("spin_speed", f)'), "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::spinSpeed", problems[0])

    def test_a_member_of_the_same_name_on_another_class_does_not_count(self):
        binding = self.without('.def("spin_speed", f)') + ' nb::class_<Gadget>(m, "Gadget").def("spin_speed", f);'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::spinSpeed", problems[0])

    def test_a_free_function_of_the_same_name_does_not_bind_a_member(self):
        binding = self.without('.def("spin_speed", f)') + ' m.def("spin_speed", f);'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::spinSpeed", problems[0])

    def test_a_member_of_the_same_name_does_not_bind_a_free_function(self):
        binding = self.without(' m.def("do_thing", f);').replace(
            '.def("inline_body", g)', '.def("inline_body", g).def("do_thing", f)'
        )
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("doThing", problems[0])

    def test_a_constructor_is_bound_by_nb_init(self):
        problems = self.run_check(self.without(".def(nb::init<int>())"), "")
        self.assertEqual(1, len(problems))
        self.assertIn("Widget::Widget", problems[0])

    def test_a_constructor_is_bound_by_a_def_of_dunder_init(self):
        binding = self.FULL.replace(".def(nb::init<int>())", '.def("__init__", g)')
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_constructor_is_bound_by_registering_the_exception(self):
        binding = self.without(".def(nb::init<int>())") + ' nb::exception<Widget>(m, "WidgetError", base);'
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_def_on_a_receiver_the_check_cannot_attribute_is_reported(self):
        binding = self.FULL + ' auto cls = nb::class_<Widget>(m, "Widget"); cls.def("extra", f);'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("cls", problems[0])
        self.assertIn("extra", problems[0])

    def test_a_call_of_a_binding_helper_binds_the_function_it_names(self):
        binding = self.without(' m.def("do_thing", f);') + ' defMotion(m, "do_thing", f, "doc", nb::arg("a"));'
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_helper_the_check_was_not_taught_binds_nothing(self):
        binding = self.without(' m.def("do_thing", f);') + ' defOther(m, "do_thing", f, "doc", nb::arg("a"));'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("doThing", problems[0])

    def test_a_helper_called_on_another_receiver_binds_nothing(self):
        binding = self.without(' m.def("do_thing", f);') + ' defMotion(sub, "do_thing", f);'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("doThing", problems[0])

    def test_the_name_of_a_helper_inside_a_docstring_binds_nothing(self):
        binding = self.without(' m.def("do_thing", f);') + ' m.def("other", f, "see defMotion(m, \\"do_thing\\", f)");'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("doThing", problems[0])

    def test_a_def_on_an_expression_is_reported(self):
        binding = self.FULL + ' wrap(nb::class_<Widget>(m, "Widget")).def("extra", f);'
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("an expression", problems[0])
        self.assertIn("extra", problems[0])

    def test_a_class_is_read_wherever_its_statement_starts_like_an_enum(self):
        for opener in ('auto widget = nb::class_<Widget>(m, "Widget")', 'nanobind::class_<Widget>(m, "Widget")'):
            binding = self.FULL.replace('nb::class_<Widget>(m, "Widget")', opener)
            self.assertEqual([], self.run_check(binding, ""), opener)
            problems = self.run_check(binding.replace('.def("spin_speed", f)', ""), "")
            self.assertEqual(1, len(problems), opener)
            self.assertIn("Widget::spinSpeed", problems[0])

    def test_a_preprocessor_line_between_bindings_does_not_hide_them(self):
        binding = self.WIDGET + "\n#define LOCAL(x) \\\n   x\n" + self.FREE + "\n#pragma once\n" + self.LEVEL
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_preprocessor_conditional_in_a_binding_source_is_reported(self):
        for opener in ("#if 0", "#ifdef FEATURE", "#ifndef FEATURE"):
            binding = self.WIDGET + f"\n{opener}\n" + self.FREE + "\n#endif\n" + self.LEVEL
            problems = self.run_check(binding, "")
            self.assertEqual(1, len(problems), opener)
            self.assertIn("w.cpp", problems[0])
            self.assertIn(opener, problems[0])
            self.assertIn("which branch is compiled", problems[0])

    def test_a_commented_out_conditional_is_not_reported(self):
        binding = self.FULL + "\n// #if 0\n/* #endif */\n"
        self.assertEqual([], self.run_check(binding, ""))

    def test_the_message_tells_what_to_write_for_each_kind_of_function(self):
        expected = {
            ' m.def("do_thing", f);': 'm.def("do_thing")',
            '.def("spin_speed", f)': '.def("spin_speed") in nb::class_<Widget>',
            ".def(nb::init<int>())": "a constructor of Widget",
        }
        for removed, hint in expected.items():
            problems = self.run_check(self.without(removed), "")
            self.assertEqual(1, len(problems), removed)
            self.assertIn(hint, problems[0])

    def test_not_exposed_entry_satisfies_the_check(self):
        problems = self.run_check(self.without('.def("spin_speed", f)'), "Widget::spinSpeed  # raw access\n")
        self.assertEqual([], problems)

    def test_a_free_function_is_listed_by_its_name(self):
        problems = self.run_check(self.without(' m.def("convert", f);'), "convert\n")
        self.assertEqual([], problems)

    def test_an_entry_without_its_class_does_not_cover_a_member(self):
        problems = self.run_check(self.without('.def("spin_speed", f)'), "spinSpeed\n")
        self.assertEqual(2, len(problems))
        self.assertTrue(any("Widget::spinSpeed" in problem and "no binding" in problem for problem in problems))
        self.assertTrue(any("spinSpeed: listed in not_exposed.txt" in problem for problem in problems))

    def test_fails_on_a_stale_not_exposed_entry(self):
        problems = self.run_check(self.FULL, "vanished\n")
        self.assertEqual(1, len(problems))
        self.assertIn("vanished", problems[0])

    def test_an_enum_bound_with_extra_arguments_keeps_its_members_checked(self):
        arithmetic = 'nb::enum_<Level>(m, "Level", nb::is_arithmetic())'
        binding = self.FULL.replace('nb::enum_<Level>(m, "Level")', arithmetic)
        self.assertEqual([], self.run_check(binding, ""))
        self.assertEqual(1, len(self.run_check(binding.replace('.value("High", Level::High)', ""), "")))

    def test_a_semicolon_in_an_enum_member_docstring_does_not_cut_the_chain(self):
        binding = self.FULL.replace('.value("Low", Level::Low)', '.value("Low", Level::Low, "low; not high")')
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_character_literal_in_an_enum_chain_does_not_merge_the_next_chain(self):
        binding = self.FULL.replace('.value("Low", Level::Low)', ".value(\"Low\", Level::Low, nb::arg('('))")
        binding += ' nb::enum_<Other>(m, "Other").value("Zed", Other::Zed);'
        self.assertEqual([], self.run_check(binding, "", header=HEADER + self.OTHER))

    def test_an_enum_whose_statement_does_not_start_with_nb_enum_is_still_checked(self):
        missing = self.FULL.replace('.value("High", Level::High)', "")
        for opener in ('auto level = nb::enum_<Level>(m, "Level")', 'nanobind::enum_<Level>(m, "Level")'):
            binding = missing.replace('nb::enum_<Level>(m, "Level")', opener)
            problems = self.run_check(binding, "")
            self.assertEqual(1, len(problems), opener)
            self.assertIn("High", problems[0])

    def test_a_bound_enum_that_no_header_declares_is_reported(self):
        problems = self.run_check(self.FULL + ' nb::enum_<Ghost>(m, "Ghost").value("Zed", Ghost::Zed);', "")
        self.assertEqual(1, len(problems))
        self.assertIn("Ghost", problems[0])

    def test_an_enum_struct_in_a_header_is_compared_like_an_enum_class(self):
        header = HEADER.replace("enum class Level", "enum struct Level")
        self.assertEqual([], self.run_check(self.FULL, "", header=header))
        problems = self.run_check(self.without('.value("High", Level::High)'), "", header=header)
        self.assertEqual(1, len(problems))
        self.assertIn("High", problems[0])

    def test_a_value_the_check_cannot_place_is_reported(self):
        problems = self.run_check(self.FULL + ' level.value("Extra", Level::High);', "")
        self.assertEqual(1, len(problems))
        self.assertIn("Extra", problems[0])

    def test_an_unbalanced_parenthesis_in_a_docstring_does_not_merge_the_next_chain(self):
        other = ' nb::enum_<Other>(m, "Other").value("Zed", Other::Zed);'
        for docstring in ('"returns 1) the speed"', '"smile :("', '"a \\" b) c"'):
            binding = self.FULL.replace('.value("Low", Level::Low)', f'.value("Low", Level::Low, {docstring})') + other
            self.assertEqual([], self.run_check(binding, "", header=HEADER + self.OTHER), docstring)

    def test_the_check_names_a_header_whose_braces_do_not_balance(self):
        problems = self.run_check("", "", header=Unbalanced.CONDITIONAL)
        self.assertEqual(1, len(problems))
        self.assertIn("w.hpp", problems[0])
        self.assertIn("balance", problems[0])

    def test_fails_on_an_entry_for_a_function_that_is_bound(self):
        for entry in ("Widget::spinSpeed", "doThing"):
            problems = self.run_check(self.FULL, entry + "\n")
            self.assertEqual(1, len(problems), entry)
            self.assertIn(f"{entry}: listed in not_exposed.txt but bound", problems[0])

    def test_fails_when_the_header_names_an_enumerator_the_binding_lacks(self):
        problems = self.run_check(self.FULL.replace('.value("High", Level::High)', ""), "")
        self.assertEqual(1, len(problems))
        self.assertIn("High", problems[0])

    def test_fails_when_the_binding_has_a_member_the_header_does_not_name(self):
        problems = self.run_check(self.FULL.replace('.value("Low"', '.value("Medium", Level::Medium).value("Low"'), "")
        self.assertEqual(1, len(problems))
        self.assertIn("Medium", problems[0])

    def test_reserved_members_stand_for_codes_the_header_does_not_name(self):
        binding = self.FULL.replace('.value("Low"', '.value("Reserved3", Level(3)).value("Low"')
        self.assertEqual([], self.run_check(binding, ""))

    def test_a_member_bound_with_a_docstring_is_still_paired(self):
        binding = self.FULL.replace('.value("Low", Level::Low)', '.value("Low", Level::High, "the low one")')
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Level::High", problems[0])

    def test_a_character_literal_does_not_hide_the_statements_after_it(self):
        binding = self.FULL.replace('.def("spin_speed", f)', ".def(\"spin_speed\", f, nb::arg('(')) ").replace(
            ' m.def("do_thing", f);', ""
        )
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("doThing", problems[0])

    def test_a_binding_function_is_read_whatever_its_first_statement(self):
        body = self.FULL.replace(" m.def", "\n   m.def").replace(" nb::enum_", "\n   nb::enum_")
        for first in (self.WIDGET, ' m.def("do_thing", f);', self.LEVEL.strip()):
            source = "#include <nanobind/nanobind.h>\n#include <Robotiq/w.hpp>\n\nvoid bindW(nb::module_& m)\n{\n"
            rest = body.replace(first, "")
            binding = source + "   " + first + "\n   " + rest.strip() + "\n}\n"
            self.assertEqual([], self.run_check(binding, ""), first)

    def test_an_enum_bound_with_extra_arguments_keeps_its_pairs_checked(self):
        arithmetic = 'nb::enum_<Level>(m, "Level", nb::is_arithmetic())'
        binding = self.FULL.replace('nb::enum_<Level>(m, "Level")', arithmetic)
        both = '.value("Low", Level::Low).value("High", Level::High)'
        swapped = binding.replace(both, '.value("Low", Level::High).value("High", Level::Low)')
        self.assertEqual(2, len(self.run_check(swapped, "")))

    def test_a_named_member_bound_through_a_cast_is_reported(self):
        binding = self.FULL.replace('.value("Low", Level::Low)', '.value("Low", static_cast<Level>(1))')
        problems = self.run_check(binding, "")
        self.assertEqual(1, len(problems))
        self.assertIn("Low", problems[0])
        self.assertIn("Level::Low", problems[0])

    def test_an_enum_bound_under_its_namespace_is_still_checked(self):
        qualified = self.FULL.replace('nb::enum_<Level>(m, "Level")', 'nb::enum_<Robotiq::Level>(m, "Level")')
        self.assertEqual([], self.run_check(qualified, ""))
        problems = self.run_check(qualified.replace('.value("High", Level::High)', ""), "")
        self.assertEqual(1, len(problems))
        self.assertIn("High", problems[0])
        swapped = qualified.replace('.value("Low", Level::Low)', '.value("Low", Level::High)')
        self.assertTrue(any("Level::High" in problem for problem in self.run_check(swapped, "")))

    def test_an_enumerator_written_with_a_leading_scope_operator_is_paired(self):
        binding = self.FULL.replace('.value("Low", Level::Low)', '.value("Low", ::Robotiq::Level::Low)')
        self.assertEqual([], self.run_check(binding, ""))

    def test_the_enums_of_every_header_are_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "include").mkdir()
            (root / "include" / "a.hpp").write_text(HEADER)
            (root / "include" / "b.hpp").write_text("namespace Robotiq { enum class Extra { Zed, Yak }; }\n")
            (root / "src").mkdir()
            other = ' nb::enum_<Extra>(m, "Extra").value("Zed", Extra::Zed).value("Yak", Extra::Yak);'
            (root / "src" / "w.cpp").write_text(self.without('.value("High", Level::High)') + other)
            (root / "not_exposed.txt").write_text("")
            headers = [root / "include" / "a.hpp", root / "include" / "b.hpp"]
            problems = cp.check(headers, root / "src", root / "not_exposed.txt")
        self.assertEqual(1, len(problems))
        self.assertIn("High", problems[0])

    def test_fails_when_a_member_is_bound_to_another_enumerator(self):
        swapped = '.value("Low", Level::High).value("High", Level::Low)'
        binding = self.FULL.replace('.value("Low", Level::Low).value("High", Level::High)', swapped)
        problems = self.run_check(binding, "")
        self.assertEqual(2, len(problems))
        self.assertTrue(any("Low" in problem and "Level::High" in problem for problem in problems))
        self.assertTrue(any("High" in problem and "Level::Low" in problem for problem in problems))


class Main(unittest.TestCase):
    def run_main(self, src):
        return subprocess.run(
            [sys.executable, str(TOOLS / "check_parity.py"), "--src", str(src)], capture_output=True, text=True
        )

    def copy_src(self, tmp):
        target = pathlib.Path(tmp) / "src"
        shutil.copytree(PROJECT / "bindings" / "src", target)
        return target

    def test_the_real_tree_passes(self):
        result = self.run_main(PROJECT / "bindings" / "src")
        self.assertEqual(0, result.returncode, result.stderr)

    def test_a_missing_binding_in_the_real_sources_fails_and_names_the_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.copy_src(tmp)
            control = src / "control.cpp"
            control.write_text(control.read_text().replace('"move_to"', '"renamed"'))
            result = self.run_main(src)
        self.assertEqual(1, result.returncode)
        self.assertIn("moveTo", result.stderr)

    def mutate(self, source, *replacements):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.copy_src(tmp)
            path = src / source
            text = path.read_text()
            for old, new in replacements:
                self.assertIn(old, text)
                text = text.replace(old, new)
            path.write_text(text)
            return self.run_main(src)

    def test_a_member_whose_name_is_bound_on_another_class_fails(self):
        raw = ('.def("raw", &FaultStatus::raw)', '.def("renamed", &FaultStatus::raw)')
        result = self.mutate("fault_status.cpp", raw)
        self.assertEqual(1, result.returncode)
        self.assertIn("FaultStatus::raw", result.stderr)

    def test_a_member_whose_name_is_also_a_field_elsewhere_fails(self):
        flags = ".def(\"%s\", &GripperStatusFlags::objectDetection)"
        result = self.mutate("status.cpp", (flags % "object_detection", flags % "renamed"))
        self.assertEqual(1, result.returncode)
        self.assertIn("GripperStatusFlags::objectDetection", result.stderr)

    def test_a_gripper_without_its_constructor_fails(self):
        result = self.mutate("gripper.cpp", ('"__init__"', '"renamed"'))
        self.assertEqual(1, result.returncode)
        self.assertIn("Gripper::Gripper", result.stderr)

    def test_swapped_enum_member_names_in_the_real_sources_fail(self):
        moving = '.value("Moving", ObjectDetection::%s)'
        there = '.value("AtRequestedPosition", ObjectDetection::%s)'
        result = self.mutate(
            "status.cpp",
            (moving % "Moving", moving % "AtRequestedPosition"),
            (there % "AtRequestedPosition", there % "Moving"),
        )
        self.assertEqual(1, result.returncode)
        self.assertEqual(2, result.stderr.count("is bound to ObjectDetection::"))

    def test_a_missing_enum_member_in_the_real_sources_fails_and_names_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.copy_src(tmp)
            motion = src / "motion_outcome.cpp"
            motion.write_text(motion.read_text().replace('.value("NotSent", MotionOutcome::NotSent)', ""))
            result = self.run_main(src)
        self.assertEqual(1, result.returncode)
        self.assertIn("NotSent", result.stderr)


if __name__ == "__main__":
    unittest.main()
