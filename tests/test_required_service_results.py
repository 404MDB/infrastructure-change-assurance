import json
import unittest

from src.candidate_report import parse_required_service_results


def make_requirements():
    return {
        "schema_version": 1,
        "source_namespace": "ica-client",
        "target_host": "10.200.1.2",
        "services": [
            {
                "name": "website",
                "port": 80,
                "path": "/",
                "expected_status": 200,
            },
            {
                "name": "internal-api",
                "port": 8080,
                "path": "/health",
                "expected_status": 204,
            },
        ],
        "connect_timeout_seconds": 3,
        "max_time_seconds": 5,
    }


def make_results(requirements):
    return [
        {
            "phase": phase,
            **service,
            "status": "passed",
            "http_status": service["expected_status"],
            "curl_exit_code": 0,
        }
        for phase in ("baseline", "impact", "recovery")
        for service in requirements["services"]
    ]


def encode(results):
    return "\n".join(
        "ICA_SERVICE " + json.dumps(item)
        for item in results
    )


class RequiredServiceResultTests(unittest.TestCase):

    def setUp(self):
        self.requirements = make_requirements()
        self.stages = {
            "baseline": "passed",
            "impact": "passed",
            "recovery": "passed",
        }
        self.events = make_results(self.requirements)

    def parse(self):
        return parse_required_service_results(
            encode(self.events),
            self.stages,
            self.requirements,
        )

    def test_all_services_pass(self):
        results, errors = self.parse()
        self.assertEqual(len(results), 6)
        self.assertEqual(errors, [])

    def test_configurable_service_count(self):
        self.requirements["services"] = [
            {
                "name": "health",
                "port": 9090,
                "path": "/status",
                "expected_status": 204,
            }
        ]
        self.events = make_results(self.requirements)

        results, errors = self.parse()

        self.assertEqual(len(results), 3)
        self.assertEqual(errors, [])
        self.assertEqual(results[0]["port"], 9090)

    def test_timeout_matches_failed_impact(self):
        self.events[3].update(
            status="failed",
            http_status=None,
            curl_exit_code=28,
        )
        self.stages["impact"] = "failed"

        results, errors = self.parse()

        self.assertEqual(errors, [])
        self.assertEqual(results[3]["name"], "internal-api")
        self.assertEqual(results[3]["status"], "failed")

    def test_unexpected_http_status(self):
        self.events[3].update(
            status="failed",
            http_status=200,
        )
        self.stages["impact"] = "failed"

        results, errors = self.parse()

        self.assertEqual(errors, [])
        self.assertEqual(results[3]["status"], "failed")

    def test_unknown_service_name(self):
        self.events[0]["name"] = "unknown"
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_port_mismatch(self):
        self.events[0]["port"] = 443
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_path_mismatch(self):
        self.events[0]["path"] = "/wrong"
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_expected_status_mismatch(self):
        self.events[0]["expected_status"] = 404
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_missing_service_result(self):
        self.events.pop()
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_duplicate_service_result(self):
        self.events.append(self.events[0].copy())
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_stage_contradicts_service(self):
        self.events[3].update(
            status="failed",
            http_status=None,
            curl_exit_code=28,
        )
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_status_contradicts_http_response(self):
        self.events[3]["http_status"] = 404
        _, errors = self.parse()
        self.assertTrue(errors)

    def test_malformed_json(self):
        output = encode(self.events) + "\nICA_SERVICE {broken"

        _, errors = parse_required_service_results(
            output,
            self.stages,
            self.requirements,
        )

        self.assertTrue(errors)

    def test_early_validation_failure(self):
        self.stages["impact"] = "not_run"
        self.stages["recovery"] = "not_run"
        self.events = self.events[:2]

        results, errors = self.parse()

        self.assertEqual(len(results), 2)
        self.assertEqual(errors, [])

    def test_results_without_stage(self):
        self.stages["impact"] = "not_run"
        _, errors = self.parse()
        self.assertTrue(errors)


if __name__ == "__main__":
    unittest.main()
