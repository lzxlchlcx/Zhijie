import unittest
from evaluation.metrics import confusion_matrix, ratio, strict_threshold, deduplicate_assets, deduplicate_risks


class MetricsTests(unittest.TestCase):
    def test_known_matrix_and_chain_dedup(self):
        labels = [{'event_id': str(i), 'malicious': i < 4} for i in range(8)]
        decisions = [{'event_id': str(i), 'alerted': i in (0, 1, 2, 4)} for i in range(8)]
        decisions += [{'event_id': '0', 'alerted': True}] * 10
        result = confusion_matrix(labels, decisions)
        self.assertEqual([result[k] for k in ('TP', 'FP', 'FN', 'TN')], [3, 1, 1, 3])
        self.assertEqual(result['TPR']['value'], .75)
        self.assertEqual(result['FPR']['value'], .25)
        self.assertEqual(result['Precision']['value'], .75)
        self.assertEqual(result['Accuracy']['value'], .75)

    def test_random_id_renaming_does_not_change_scores(self):
        import uuid
        labels = [{'event_id': 'C2-A-1', 'malicious': True}, {'event_id': 'B-SUP-2', 'malicious': False}]
        decisions = [{'event_id': 'C2-A-1', 'alerted': True}, {'event_id': 'B-SUP-2', 'alerted': False}]
        mapping = {row['event_id']: str(uuid.uuid4()) for row in labels}
        renamed_labels = [{**row, 'event_id': mapping[row['event_id']]} for row in labels]
        renamed_decisions = [{**row, 'event_id': mapping[row['event_id']]} for row in decisions]
        self.assertEqual(confusion_matrix(labels, decisions), confusion_matrix(renamed_labels, renamed_decisions))

    def test_strict_80_attack_boundary(self):
        self.assertFalse(strict_threshold(4, 80, '<', '0.05'))
        self.assertTrue(strict_threshold(3, 80, '<', '0.05'))
        self.assertFalse(strict_threshold(76, 80, '>', '0.95'))
        self.assertTrue(strict_threshold(77, 80, '>', '0.95'))

    def test_na_and_missing_records(self):
        self.assertIsNone(ratio(0, 0)['value'])
        self.assertEqual(ratio(0, 0)['reason'], 'zero_denominator')
        self.assertIsNone(strict_threshold(0, 0, '<', .05))
        empty = confusion_matrix([], [])
        self.assertIsNone(empty['Accuracy']['value'])
        with self.assertRaises(ValueError):
            confusion_matrix([{'event_id': 'x', 'malicious': False}], [])
        with self.assertRaises(ValueError):
            confusion_matrix([], [{'event_id': 'x', 'alerted': True}])

    def test_asset_risk_dedup(self):
        asset = {'asset_type': 'mcp', 'normalized_instance_key': 'tenant/server@v1'}
        risk = {'asset_id': 'a', 'risk_type': 'exfil', 'evidence_location': 'file:5'}
        self.assertEqual(len(deduplicate_assets([asset, asset])), 1)
        self.assertEqual(len(deduplicate_risks([risk, risk])), 1)


if __name__ == '__main__':
    unittest.main()
