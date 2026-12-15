import unittest
from error_classifier import classify_error


class ErrorClassifierTests(unittest.TestCase):
    def test_error_classes(self):
        cases = {
            "This content isn't available to everyone: certain audiences": 'audience-restricted',
            'Login required to view this content': 'login-required',
            'Unsupported URL': 'unsupported-url',
            'There is no video in this post': 'unsupported-photo',
            'HTTP Error 429: Too Many Requests': 'transient-rate-limit',
            'unexpected extractor failure': 'other',
            '': 'other',
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(classify_error(message), expected)

    def test_cause_specific_classes(self):
        cases = {
            'ERROR: [Instagram] X: Instagram sent an empty media response': 'empty-media',
            'Requested content is not available, rate-limit reached or login required': 'login-required',
            'Sign in to confirm your age': 'audience-restricted',
            'Unsupported URL: https://example.test/x': 'unsupported-url',
            'There is no video in this post': 'unsupported-photo',
            'HTTP Error 503: Service Unavailable': 'transient-network',
            'HTTP Error 502: Bad Gateway': 'transient-network',
            '[Errno -2] Name or service not known': 'transient-network',
            'TimeoutExpired': 'transient-network',
            'Connection reset by peer': 'transient-network',
            'Read timed out.': 'transient-network',
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(classify_error(message), expected)


if __name__ == '__main__':
    unittest.main()
