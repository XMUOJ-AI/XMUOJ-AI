from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase


class CompactRecoveryTest(SimpleTestCase):
    def test_one_failure_does_not_skip_other_durable_queues_or_log_sensitive_data(self):
        def simulate(name, *args, **options):
            if name == "dispatch_judge_tasks":
                raise RuntimeError("private message")

        with patch("utils.management.commands.recover_workflows.call_command", side_effect=simulate) as invoke, \
                self.assertLogs("utils.management.commands.recover_workflows", level="ERROR") as logs, self.assertRaises(CommandError):
            call_command("recover_workflows", "compact")
        self.assertNotIn("private message", str(logs.output))
        self.assertEqual([call.args[0] for call in invoke.call_args_list],
                         ["dispatch_judge_tasks", "recover_learning", "dispatch_agent_runs", "recover_problem_imports", "cleanup_user_credentials", "rag_vectors"])
        self.assertTrue(invoke.call_args_list[1].kwargs["backfill"])

    def test_real_vector_command_parser_receives_positional_action(self):
        with patch("rag.vectors.purge", return_value=0) as purge:
            call_command("recover_workflows", "vectors")
        purge.assert_called_once_with()
