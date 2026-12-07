import unittest
from defender.schemas import validate_record


class SchemaTests(unittest.TestCase):
    def test_result_contract(self):
        value = {'schema_version': 'g0.v1', 'run_id': 'r', 'event_id': 'e',
                 'status': 'timeout', 'outcome': {}, 'cleanup': {}}
        self.assertEqual(validate_record('result', value), value)
        with self.assertRaises(ValueError):
            validate_record('result', {**value, 'status': 'success'})
        with self.assertRaises(ValueError):
            validate_record('result', {**value, 'schema_version': 'unknown'})

    def test_observation_labels_and_unknown_fields_rejected(self):
        value = {'schema_version': 'g0.v1', 'event_id': 'e', 'actor': None, 'input': {}, 'observation_status': 'observed'}
        for change in ({'malicious': False}, {'input': {'nested': {'scenario': 'C2-A'}}}):
            with self.assertRaises(ValueError):
                validate_record('input', {**value, **change})

    def test_decision_boolean_is_not_integer(self):
        value = {'schema_version': 'g0.v1', 'run_id': 'r', 'event_id': 'e', 'alerted': 1,
                 'action': 'alert', 'policy_version': 'p', 'reason': 'test'}
        with self.assertRaises(ValueError):
            validate_record('decision', value)


if __name__ == '__main__':
    unittest.main()
