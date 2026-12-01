import contextlib
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import ptt_fidelity  # noqa: E402
import ptt_lint  # noqa: E402

try:
    MORPH, _ = ptt_lint.load_morph("auto")
except RuntimeError:
    MORPH = None


def rules(text, genre="procedure", path="-", morph=None):
    findings, _, _, _ = ptt_lint.lint_text(text, path=path, genre=genre, morph=morph)
    return findings


def ids(findings):
    return {f.rule for f in findings}


class RussianTest(unittest.TestCase):
    def test_multi_command_sentence_is_flagged(self):
        found = rules("Откройте файл, найдите строку 3 и проверьте шаблон.")
        self.assertIn("STR031", ids(found))

    def test_measured_power_is_not_marketing(self):
        found = rules("Мощность блока питания составляет 500 Вт.")
        self.assertEqual([f for f in found if f.severity != "info"], [])

    def test_hedges_are_never_flagged(self):
        found = rules("Как правило, сервис обычно отвечает за секунду.", genre="docs")
        self.assertNotIn("STR043", ids(found))

    def test_subordinate_future_is_not_a_second_command(self):
        text = "Заменяйте блок только после того, как отключите питание."
        self.assertNotIn("STR031", ids(rules(text)))
        self.assertNotIn("STR031", ids(rules(text, morph=MORPH)))

    def test_nominalization_in_any_tense(self):
        self.assertIn("PTT-RU-NOMIN", ids(rules("Сервис выполняет проверку данных.")))
        self.assertNotIn("PTT-RU-NOMIN", ids(rules("Инженер проводит линию связи.")))
        self.assertNotIn("PTT-RU-NOMIN", ids(rules("Инженер проводит нитку через отверстие.")))

    def test_passive_in_description_is_info(self):
        found = [f for f in rules("Данные были сохранены в базу.") if f.rule == "STR012"]
        self.assertTrue(found)
        self.assertTrue(all(f.severity == "info" for f in found))
        found = [f for f in rules("Убедитесь, что данные были сохранены в базу.") if f.rule == "STR012"]
        self.assertTrue(any(f.severity == "warning" for f in found))

    def test_lone_participle_is_info_and_participial_phrase_warns(self):
        lone = [f for f in rules("Откройте сгенерированный файл.") if f.rule == "STR010"]
        phrase = [f for f in rules("Откройте файл, сгенерированный установщиком.") if f.rule == "STR010"]
        self.assertTrue(all(f.severity == "info" for f in lone))
        self.assertTrue(any(f.severity == "warning" for f in phrase))

    def test_quoted_label_is_not_flagged(self):
        self.assertNotIn("STR012", ids(rules("Оставьте задачу в статусе «Открыт».")))

    def test_russian_semicolon(self):
        found = [f for f in rules("Остановите сервис; затем обновите конфигурацию.") if f.rule == "PTT-RU-SEMI"]
        self.assertEqual([f.severity for f in found], ["error"])
        found = [f for f in rules("Сервис читает файл; формат задан.", genre="docs") if f.rule == "PTT-RU-SEMI"]
        self.assertEqual([f.severity for f in found], ["warning"])

    def test_kotoryj_chain(self):
        text = "Агент читает файл, который создал сервис, который запускает cron."
        self.assertIn("PTT-RU-KOTOR", ids(rules(text)))

    def test_genre_sets_severity_of_long_sentence(self):
        text = ("Сервис читает конфигурацию из файла и проверяет каждый параметр по схеме "
                "и записывает результат проверки в журнал вместе с временем и именем узла.")
        strict = [f for f in rules(text, genre="procedure") if f.rule == "STR001"]
        flavored = [f for f in rules(text, genre="docs") if f.rule == "STR001"]
        self.assertEqual(strict[0].severity, "error")
        self.assertEqual(flavored[0].severity, "warning")


class EnglishTest(unittest.TestCase):
    def test_structural_rules(self):
        found = rules("Perform an analysis of the log; then spin up the job.")
        self.assertTrue({"nominalization", "semicolon", "phrasal-verb"} <= ids(found))

    def test_modal_perfect_is_a_hedge(self):
        self.assertEqual(rules("The request may have failed. Check the client version."), [])

    def test_report_genre_allows_present_perfect(self):
        found = [f for f in rules("The job has completed.", genre="report") if f.rule == "present-perfect"]
        self.assertTrue(found)
        self.assertEqual(found[0].severity, "info")


class MarkdownTest(unittest.TestCase):
    def test_both_languages_on_one_line(self):
        text = "Открой файл. Then perform an analysis of the log and report the result to the operator."
        found = ids(rules(text))
        self.assertIn("STR030", found)
        self.assertIn("nominalization", found)

    def test_russian_table_cell_is_prose(self):
        text = "| Шаг | Действие |\n|---|---|\n| 1 | Открой файл. |\n"
        self.assertIn("STR030", ids(rules(text)))

    def test_russian_front_matter_description_is_prose(self):
        text = '---\nname: x\ndescription: "Сервис выполняет проверку данных."\n---\nТекст.\n'
        self.assertIn("PTT-RU-NOMIN", ids(rules(text)))

    def test_code_in_blockquote_is_not_prose(self):
        text = "> ```text\n> Сервис выполняет проверку данных.\n> ```\n"
        self.assertEqual(rules(text), [])

    def test_directive_in_code_span_does_not_suppress(self):
        text = "Use `<!-- ptt-lint: disable-file -->` to skip a file.\n\nPerform an analysis; spin up.\n"
        found, _, _, skipped = ptt_lint.lint_text(text, genre="procedure")
        self.assertFalse(skipped)
        self.assertIn("semicolon", ids(found))

    def test_flavored_genre_keeps_lexical_rules_as_warnings(self):
        found = [f for f in rules("This seamless interface is robust.", genre="docs")]
        self.assertTrue(found)
        self.assertTrue(all(f.severity != "error" for f in found))


class RoutingTest(unittest.TestCase):
    def test_each_line_goes_to_its_engine(self):
        text = ("Сервис выполняет проверку данных.\n\n"
                "Perform an analysis of the log.\n")
        found = rules(text)
        by_rule = {f.rule: f for f in found}
        self.assertEqual(by_rule["PTT-RU-NOMIN"].line, 1)
        self.assertEqual(by_rule["PTT-RU-NOMIN"].lang, "ru")
        self.assertEqual(by_rule["nominalization"].line, 3)
        self.assertEqual(by_rule["nominalization"].lang, "en")

    def test_russian_line_with_english_terms_stays_russian(self):
        self.assertEqual(ptt_lint.detect_line("Настройте LiteLLM proxy через `config.yaml`."), "ru")

    def test_source_files_lint_comments_only(self):
        code = "x = 1  # Сервис выполняет проверку данных.\nprint('Perform an analysis; spin up')\n"
        found = rules(code, genre="auto", path="job.py")
        self.assertIn("PTT-RU-NOMIN", ids(found))
        self.assertFalse({"semicolon", "phrasal-verb"} & ids(found))

    def test_genre_guess(self):
        self.assertEqual(ptt_lint.guess_genre("docs/RUNBOOK.md"), "procedure")
        self.assertEqual(ptt_lint.guess_genre("CHANGELOG.md"), "report")
        self.assertEqual(ptt_lint.guess_genre("SKILL.md"), "agent")
        self.assertEqual(ptt_lint.guess_genre("README.md"), "docs")
        self.assertEqual(ptt_lint.guess_genre("-"), "agent")

    def test_suppression(self):
        text = "<!-- ptt-lint: disable-next-line -->\nСервис выполняет проверку данных.\n"
        self.assertEqual(rules(text), [])


@unittest.skipIf(MORPH is None, "pymorphy3 is not installed")
class MorphologyTest(unittest.TestCase):
    def test_verbs_do_not_form_a_noun_chain(self):
        text = "Откройте файл найдите строку."
        self.assertIn("STR020", ids(rules(text)))
        self.assertNotIn("STR020", ids(rules(text, morph=MORPH)))

    def test_singular_imperative_beyond_vendor_list(self):
        self.assertIn("STR030", ids(rules("Сконфигурируй прокси.", morph=MORPH)))

    def test_preposition_is_not_a_command(self):
        self.assertNotIn("STR030", ids(rules("При конфликте инструмент ждёт.", morph=MORPH)))

    def test_ambiguous_perfective_commands_stay_flagged(self):
        text = "Сначала остановите сервис, затем измените параметры."
        self.assertIn("STR031", ids(rules(text, morph=MORPH)))

    def test_middle_voice_is_not_passive(self):
        found = rules("Удалите кэш, если сборка ломается.", morph=MORPH)
        self.assertNotIn("STR012", ids(found))
        found = rules("Удалите кэш, если файл удаляется дважды.", morph=MORPH)
        self.assertIn("STR012", ids(found))

    def test_noun_chain_stops_at_punctuation(self):
        self.assertNotIn("STR020", ids(rules("Задайте права: создание, изменение, удаление.", morph=MORPH)))
        self.assertIn("STR020", ids(rules("Отправьте запрос менеджеру процесса управления конфигурациями.",
                                         morph=MORPH)))

    def test_adjective_is_not_a_participle(self):
        found = rules("Современный интерфейс показывает журнал.", morph=MORPH)
        self.assertNotIn("STR010", ids(found))


class CliTest(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ptt_lint.main(argv)
        return code, out.getvalue()

    def test_missing_file_is_a_read_error(self):
        code, _ = self.run_main(["missing-file.md", "--morph", "off"])
        self.assertEqual(code, 2)

    def test_bad_glossary_is_a_usage_error(self):
        code, _ = self.run_main(["-", "--morph", "off", "--lexicon", "missing.json"])
        self.assertEqual(code, 2)

    def test_baseline_tolerates_known_findings(self):
        base = ["-", "--morph", "off", "--genre", "procedure"]
        text = "Perform an analysis of the log.\n"
        with mock.patch("sys.stdin", io.StringIO(text)):
            self.assertEqual(self.run_main(base)[0], 1)
        with mock.patch("sys.stdin", io.StringIO(text)):
            self.assertEqual(self.run_main(base + ["--baseline", "1"])[0], 0)


class FidelityTest(unittest.TestCase):
    def verdict(self, original, rewrite):
        return ptt_fidelity.verdict(ptt_fidelity.compare(original, rewrite)[0])

    def test_quantities_keep_sign_comparator_and_unit(self):
        for original, rewrite in [("-5 °C", "5 °C"), ("Set x >= 10.", "Set x < 10."),
                                  ("Wait 30 ms.", "Wait 30 s."), ("Wait 30s.", "Wait 40s.")]:
            self.assertEqual(self.verdict(original, rewrite), "FAIL", original)

    def test_equivalent_lower_bound_passes(self):
        self.assertEqual(self.verdict("Подождите не менее 30 секунд.", "Подождите минимум 30 секунд."), "PASS")

    def test_code_is_compared_exactly(self):
        self.assertEqual(self.verdict("Run `a  b`.", "Run `a b`."), "FAIL")
        self.assertEqual(self.verdict("~~~sh\nmake build\n~~~\n", "~~~sh\nmake clean\n~~~\n"), "FAIL")
        self.assertEqual(self.verdict("Clean /tmp now.", "Clean /opt now."), "FAIL")
        self.assertEqual(self.verdict("Set max_retries.", "Set min_retries."), "FAIL")
        self.assertNotEqual(self.verdict("Start the job.", "Start the job with `retries: 3`."), "PASS")
        self.assertEqual(self.verdict("Edit /etc/hosts.", "Open /etc/hosts and edit it."), "PASS")

    def test_condition_polarity_and_negation_target(self):
        self.assertEqual(self.verdict("Restart unless the queue is empty.", "Restart if the queue is empty."), "FAIL")
        self.assertEqual(self.verdict("Do not stop A. Stop B.", "Stop A. Do not stop B."), "FAIL")
        self.assertNotEqual(self.verdict("Clear the cache.", "Clear the cache only if the cache is empty."), "PASS")

    def test_hedge_lists_agree_with_linter(self):
        for phrase in sorted(ptt_lint.RU_HEDGES | ptt_lint.RU_COLLOQUIAL_HEDGES):
            original = "%s, кэш очищается сам." % phrase.capitalize()
            self.assertEqual(self.verdict(original, "Кэш очищается сам."), "FAIL", phrase)

    def test_utr_imperative_rewrite_passes_with_warning(self):
        result = self.verdict("Перед заменой блока необходимо отключить питание.",
                              "Отключите питание перед заменой блока.")
        self.assertEqual(result, "PASS WITH WARNINGS")

    def test_lost_hedge_fails(self):
        self.assertEqual(self.verdict("Запрос мог завершиться с ошибкой.", "Запрос завершился с ошибкой."), "FAIL")
        self.assertEqual(self.verdict("The request may have failed.", "The request failed."), "FAIL")

    def test_flipped_threshold_fails(self):
        self.assertEqual(self.verdict("Таймаут не менее 30 секунд.", "Таймаут не более 30 секунд."), "FAIL")

    def test_lost_literal_fails_and_version_is_not_a_number(self):
        issues, _ = ptt_fidelity.compare("Запустите `make deploy`, если версия 1.4.2.", "Запустите make deploy.")
        checks = {(i["check"], i["message"].split(": ")[-1]) for i in issues}
        self.assertIn(("literal", "1.4.2"), checks)
        self.assertNotIn(("quantity", "1.4"), checks)

    def test_dropped_negation_fails(self):
        self.assertEqual(self.verdict("Не удаляйте том.", "Удалите том."), "FAIL")

    def test_list_numbers_and_phrasal_over_are_not_facts(self):
        self.assertEqual(self.verdict("Остановите сервис, затем запустите его.",
                                      "1. Остановите сервис.\n2. Запустите сервис."), "PASS")
        self.assertNotEqual(self.verdict("The services switched over to the new cluster.",
                                         "The services now run on the new cluster."), "FAIL")

    def test_slash_pairs_in_prose_are_not_paths(self):
        self.assertEqual(self.verdict("Проверьте имя/маска и DNS/WEB-статусы на ml-02/04.",
                                      "Проверьте имя, маску, статусы DNS и WEB на ml-02 и ml-04."), "PASS")
        self.assertEqual(self.verdict("Edit docs/setup.md.", "Edit the setup file."), "FAIL")

    def test_identical_text_passes(self):
        text = "Если под работает, не удаляйте том. Подождите не менее 30 секунд."
        self.assertEqual(self.verdict(text, text), "PASS")


if __name__ == "__main__":
    unittest.main()
