import unittest

from scripts import f01_qualification as q


class QualificationTests(unittest.TestCase):
    def test_six_synthetic_workflows(self):
        names = set()
        for candidate in q.prep.EVIDENCE:
            for system in q.prep.build.SYSTEMS:
                name, template = q.render(candidate, system)
                names.add(name)
                for token in ("workflow_dispatch", "secrets.", "write", "pull_request_target", "upstream-smoke"):
                    self.assertNotIn(token, template)
                self.assertIn("persist-credentials: false", template)
                self.assertIn("python -m scripts.f01_sandbox " + system.removesuffix("-x64"), template)
                for event, ref in (("push", "refs/heads/main"), ("pull_request", "refs/pull/577/merge")):
                    env = {"GITHUB_REPOSITORY": q.prep.producer.PROJECT, "GITHUB_REPOSITORY_ID": "1487464566",
                           "GITHUB_REPOSITORY_OWNER_ID": "16768315", "F01_RUNNER_ENVIRONMENT": "github-hosted",
                           "RUNNER_OS": "Windows" if system == "windows-x64" else "Linux", "RUNNER_ARCH": "X64",
                           "GITHUB_WORKFLOW_REF": f"{q.prep.producer.PROJECT}/.github/workflows/{name}@{ref}",
                           "GITHUB_WORKFLOW_SHA": "a"*40, "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a"*40,
                           "GITHUB_REF": ref, "GITHUB_EVENT_NAME": event, "ImageOS": "fixture", "ImageVersion": "1"}
                    report = q.inventory(candidate, system, env)
                    self.assertFalse(report["producer_qualified"] or report["execution_authorized"])
                    self.assertEqual(report["private_required"], candidate == "openmm")
                    for key in ("GITHUB_REPOSITORY_ID", "GITHUB_REPOSITORY_OWNER_ID", "GITHUB_REF",
                                "GITHUB_SHA", "GITHUB_WORKFLOW_REF", "GITHUB_WORKFLOW_SHA", "RUNNER_OS",
                                "GITHUB_EVENT_NAME", "RUNNER_ARCH", "F01_RUNNER_ENVIRONMENT", "GITHUB_RUN_ATTEMPT"):
                        with self.assertRaises(ValueError):
                            q.inventory(candidate, system, {**env, key: "unexpected"})
        self.assertEqual(len(names), 6)
