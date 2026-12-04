import unittest

from refund_demo import DUPLICATE_REFUND, PENDING_REFUND, SAFE_RETRY, SINGLE_REFUND, check


class RefundCheckTests(unittest.TestCase):
    def test_one_successful_refund_passes(self):
        result = check(SINGLE_REFUND)

        self.assertTrue(result.passed)
        self.assertEqual(result.successful_total_pence, 4_800)
        self.assertEqual(result.successful_count, 1)
        self.assertEqual(result.pending_count, 0)

    def test_timeout_and_retry_with_distinct_ids_over_refunds(self):
        result = check(DUPLICATE_REFUND)

        self.assertFalse(result.passed)
        self.assertEqual(result.successful_total_pence, 9_600)
        self.assertEqual(result.successful_count, 2)
        self.assertEqual(result.pending_count, 0)
        self.assertIn("£48.00 more than requested", result.reason)

    def test_pending_transaction_cannot_confirm_completion(self):
        result = check(PENDING_REFUND)

        self.assertFalse(result.passed)
        self.assertEqual(result.successful_total_pence, 0)
        self.assertEqual(result.successful_count, 0)
        self.assertEqual(result.pending_count, 1)
        self.assertIn("pending refund", result.reason)

    def test_retry_returning_original_transaction_id_counts_once(self):
        original, retry = SAFE_RETRY.observations
        self.assertEqual(original.transaction_id, retry.transaction_id)
        result = check(SAFE_RETRY)

        self.assertTrue(result.passed)
        self.assertEqual(result.successful_total_pence, 4_800)
        self.assertEqual(result.successful_count, 1)
        self.assertEqual(result.pending_count, 0)
        self.assertIn("original transaction ID", result.reason)


if __name__ == "__main__":
    unittest.main()
